"""Sales Intelligence Agent — classifies lead stage and extracts sales insights from speaker transcript."""

import json
import asyncio
import re
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus


# ── Stage & Intent constants ─────────────────────────────────────────────────
VALID_STAGES = {"Suspect", "T0", "T1", "T2", "T3", "T4 Won", "T4 Loss"}
VALID_INTENT  = {"High", "Medium", "Low"}

# BCI's own company names — never use these as the customer/prospect company
_BCI_OWN_NAMES = frozenset({
    "blue chip informatics",
    "blue chip informatics pvt. ltd.",
    "blue chip informatics pvt ltd",
    "blue chip informatics private limited",
    "bluechip informatics",
    "blue chip",
    "bci",
})

# ── System prompt (stage definitions match user's specification) ──────────────
SYSTEM_PROMPT = """You are a B2B sales call analyst. Classify the lead stage from this call transcript.

Stage definitions (FOLLOW THESE EXACTLY):
- Suspect: Lead identified in our target segment but not yet connected or pitched.
- T0: First call made. Pitch given. Got email ID and info on their current system. No confirmed requirement yet. Customer agrees to receive info or future follow-up.
- T1: Customer confirmed they have a requirement. Said "call me back", asked for demo, or requested a discovery call.
- T2: Demo being scheduled. Fixing time and date for the demo.
- T3: Post-demo follow-up. Commercial discussion or pricing negotiation is happening.
- T4 Won: Customer confirmed purchase (verbal or written confirmation).
- T4 Loss: Customer explicitly rejected the offer or chose another vendor.

Sales Intent:
- High: Strong interest — asking for pricing, demo, proposal, or ready to move forward.
- Medium: Mild interest — open to information, agreed to follow-up, not yet committed.
- Low: Disinterested, vague responses, or deflecting questions.

CRITICAL EXTRACTION RULES (FOLLOW EXACTLY — DO NOT HALLUCINATE):
In these calls, a sales representative is the person who INITIATED the call. The customer/prospect is the person or company being CALLED.

- caller_name: The name of the sales representative who MADE the call (the outbound caller). Extract ONLY if explicitly stated in the transcript (e.g. "Hi, this is Ashton from Blue Chip Informatics"). If not mentioned, return empty string "".
- customer_company: The company name of the CUSTOMER/PROSPECT being called (the RECEIVING end). This is NOT the caller's company. For example, if "Ashton from Blue Chip Informatics" calls "Sturgeon Electric", then customer_company = "Sturgeon Electric". If the customer's company name is not mentioned in the conversation, return empty string "". DO NOT GUESS.
- receiver_name: The name of the CUSTOMER/PROSPECT contact (the person who answered or was asked for). This is NOT the sales rep. For example, if Ashton calls and Lou answers, receiver_name = "Lou". If the person's name is never mentioned, return empty string "". DO NOT GUESS.
- customer_pain_points: Specific business problems the CUSTOMER mentioned. If none mentioned, return empty list []. DO NOT MAKE UP pain points.

DO NOT HALLUCINATE. If information is not explicitly stated in the transcript, return empty string "" or empty list []. Never invent company names, person names, or pain points.

Return ONLY valid JSON. No explanation outside the JSON block:
{
  "lead_stage": "T0",
  "sales_intent": "Medium",
  "objections": ["list of objections the customer raised"],
  "next_action": "Specific actionable next step for the sales rep",
  "stage_reason": "One sentence explaining why this stage was assigned",
  "caller_name": "Sales rep name or empty string if not mentioned",
  "customer_company": "Customer company name or empty string if not mentioned",
  "receiver_name": "Customer contact name or empty string if not mentioned",
  "customer_pain_points": ["list of pain points mentioned, empty if none"]
}"""

USER_PROMPT_TEMPLATE = """Analyze this sales call:

Transcript:
{transcript}

Call Summary:
{summary}

Return the JSON analysis:"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _format_speaker_transcript(speaker_turns: list) -> str:
    """
    Convert diarization output to a readable 'Role: text' format.
    First speaker = Sales Rep, second speaker = Customer.
    """
    if not speaker_turns:
        return ""

    speaker_map: dict[str, str] = {}
    roles = ["Sales Rep", "Customer", "Participant 3", "Participant 4"]

    lines = []
    for turn in speaker_turns:
        spk  = turn.get("speaker", "Speaker 1") if isinstance(turn, dict) else turn.speaker
        text = turn.get("text", "")             if isinstance(turn, dict) else turn.text
        if spk not in speaker_map:
            speaker_map[spk] = roles[min(len(speaker_map), len(roles) - 1)]
        lines.append(f"{speaker_map[spk]}: {text.strip()}")

    return "\n".join(lines)


def _extract_json(raw: str) -> dict:
    """Extract JSON object from LLM output (handles markdown code blocks)."""
    # Strip ```json ... ``` wrappers
    raw = re.sub(r"```(?:json)?", "", raw).strip("`").strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(raw)
    except Exception:
        return {}


def _clean(data: dict) -> dict:
    """Validate and normalise LLM output."""
    stage   = data.get("lead_stage", "T0")
    intent  = data.get("sales_intent", "Medium")
    stage   = stage  if stage  in VALID_STAGES else "T0"
    intent  = intent if intent in VALID_INTENT  else "Medium"

    objs = data.get("objections", [])
    if not isinstance(objs, list):
        objs = [str(objs)] if objs else []

    pains = data.get("customer_pain_points", [])
    if not isinstance(pains, list):
        pains = [str(pains)] if pains else []

    cmp = str(data.get("customer_company", "")).strip()
    if cmp.lower() in _BCI_OWN_NAMES:
        cmp = ""

    return {
        "lead_stage":           stage,
        "sales_intent":         intent,
        "objections":           objs,
        "next_action":          str(data.get("next_action",  "Follow up with the customer.")),
        "stage_reason":         str(data.get("stage_reason", "")),
        "caller_name":          str(data.get("caller_name", "")).strip(),
        "customer_company":     cmp,
        "receiver_name":        str(data.get("receiver_name", "")).strip(),
        "customer_pain_points": pains,
    }


# ── LLM call (same priority chain as other agents) ────────────────────────────

def _analyze_sync(transcript_text: str, summary: str) -> dict:
    """Run LLM analysis synchronously — called via run_in_executor."""
    user_msg = USER_PROMPT_TEMPLATE.format(
        transcript=transcript_text[:4500],
        summary=summary or "Not available",
    )

    # ── 1. GGUF (Mistral / Qwen) ──
    from app.agents.gguf_loader import is_gguf_available, gguf_chat
    if is_gguf_available():
        try:
            raw    = gguf_chat(SYSTEM_PROMPT, user_msg, max_tokens=400, temperature=0.1)
            parsed = _extract_json(raw)
            if parsed.get("lead_stage"):
                return _clean(parsed)
        except Exception as e:
            logger.warning(f"GGUF sales analysis failed: {e}")

    # ── 2. GPT-4o-mini ──
    from config.settings import settings
    if settings.openai_api_key and settings.openai_api_key.strip():
        try:
            from openai import OpenAI
            client = OpenAI(api_key=settings.openai_api_key.strip())
            resp   = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": user_msg},
                ],
                max_tokens=400,
                temperature=0.1,
            )
            raw    = resp.choices[0].message.content.strip()
            parsed = _extract_json(raw)
            if parsed.get("lead_stage"):
                return _clean(parsed)
        except Exception as e:
            logger.warning(f"GPT sales analysis failed: {e}")

    # ── 3. Fallback defaults ──
    logger.warning("SalesIntelligenceAgent: No LLM available — returning defaults")
    return {
        "lead_stage":   "T0",
        "sales_intent": "Medium",
        "objections":   [],
        "next_action":  "Follow up with the customer.",
        "stage_reason": "Automatic analysis unavailable — manual review recommended.",
    }


# ── Agent ─────────────────────────────────────────────────────────────────────

class SalesIntelligenceAgent(BaseAgent):
    """
    Extracts structured sales intelligence from a sales call.

    Requires speaker_transcript from DiarizationAgent (runs after parallel stage).
    Sentiment is provided separately by SentimentAgent (FinBERT) — not duplicated here.

    Output fields added to TranscriptionResult:
      lead_stage       — Suspect / T0 / T1 / T2 / T3 / T4 Won / T4 Loss
      sales_intent     — High / Medium / Low
      sales_objections — JSON string of objection list
      next_action      — recommended follow-up action
      stage_reason     — explanation of stage classification
    """

    def __init__(self):
        super().__init__("SalesIntelligenceAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        from app.core.models import TranscriptionResult

        result: TranscriptionResult = input_data["transcription"]

        # Build transcript text — prefer speaker-labelled turns
        speaker_turns = result.speaker_transcript or []
        if speaker_turns:
            transcript_text = _format_speaker_transcript(
                [t.model_dump() for t in speaker_turns]
            )
            self._log(AgentStatus.RUNNING,
                      f"Analysing {len(speaker_turns)} speaker turns...")
        else:
            transcript_text = result.refined_text or result.full_text or ""
            self._log(AgentStatus.RUNNING,
                      "No speaker transcript — using refined text...")

        if not transcript_text.strip():
            self._log(AgentStatus.RUNNING, "No text available — skipping sales analysis")
            self._set_defaults(result)
            return {**input_data, "transcription": result}

        try:
            loop     = asyncio.get_running_loop()
            analysis = await loop.run_in_executor(
                None, _analyze_sync, transcript_text, result.summary or ""
            )

            result.lead_stage       = analysis["lead_stage"]
            result.sales_intent     = analysis["sales_intent"]
            result.sales_objections = json.dumps(analysis["objections"],
                                                 ensure_ascii=False)
            result.next_action      = analysis["next_action"]
            result.stage_reason     = analysis["stage_reason"]
            result.caller_name         = analysis.get("caller_name", "")
            result.customer_company    = analysis.get("customer_company", "")
            result.receiver_name       = analysis.get("receiver_name", "")
            result.customer_pain_points = json.dumps(
                analysis.get("customer_pain_points", []), ensure_ascii=False
            )

            self._log(
                AgentStatus.SUCCESS,
                f"Stage: {result.lead_stage} | "
                f"Intent: {result.sales_intent} | "
                f"Company: {result.customer_company or 'N/A'} | "
                f"Objections: {len(analysis['objections'])}"
            )

        except Exception as e:
            logger.error(f"SalesIntelligenceAgent error: {e}")
            self._log(AgentStatus.FAILED, f"Sales analysis failed: {e}")
            self._set_defaults(result)

        return {**input_data, "transcription": result}

    def _set_defaults(self, result) -> None:
        result.lead_stage       = "T0"
        result.sales_intent     = "Medium"
        result.sales_objections = "[]"
        result.next_action      = ""
        result.stage_reason     = ""
        result.caller_name         = ""
        result.customer_company    = ""
        result.receiver_name       = ""
        result.customer_pain_points = "[]"

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        return kwargs
