"""Summary Agent — uses Qwen2.5-14B GGUF → GPT-4o-mini → local BART (fallback chain)."""

import asyncio
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus


from pathlib import Path

# ── Local BART model (kept as fallback, DO NOT DELETE) ──────────────────────
_summary_pipeline = None
BASE_DIR = Path(__file__).resolve().parents[2]
LOCAL_MODEL_PATH = str(BASE_DIR / "models" / "meeting_summary")


def _get_local_model():
    global _summary_pipeline
    if _summary_pipeline is None:
        import os
        from transformers import pipeline as hf_pipeline
        model_source = (
            LOCAL_MODEL_PATH if os.path.isdir(LOCAL_MODEL_PATH)
            else "knkarthick/MEETING_SUMMARY"
        )
        logger.info(f"Loading local MEETING_SUMMARY from: {model_source}")
        _summary_pipeline = hf_pipeline("summarization", model=model_source, device=-1)
        logger.info("Local SummaryModel loaded successfully.")
    return _summary_pipeline


# ── GPT-4o-mini ──────────────────────────────────────────────────────────────

def _summarize_with_gpt(text: str, api_key: str) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    words = text.split()
    if len(words) > 6000:
        text = " ".join(words[:6000]) + " [truncated]"
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a professional sales call summarizer."},
            {"role": "user", "content": (
                "Summarize the following sales call transcript in 4–6 clear sentences. "
                "Focus on: who called, the purpose, key discussion points, any product/service mentioned, "
                "and the outcome or next step agreed upon. Be concise and professional.\n\n"
                f"Transcript:\n{text}"
            )},
        ],
        max_tokens=300,
        temperature=0.3,
    )
    return response.choices[0].message.content.strip()


# ── GGUF (Mistral / Qwen) ────────────────────────────────────────────────────

def _summarize_with_gguf(text: str) -> str:
    from app.agents.gguf_loader import gguf_chat
    words = text.split()
    if len(words) > 6000:
        text = " ".join(words[:6000]) + " [truncated]"
    return gguf_chat(
        system_prompt="You are a professional sales call summarizer.",
        user_prompt=(
            "Summarize the following sales call transcript in 4–6 clear sentences. "
            "Focus on: who called, the purpose, key discussion points, any product/service mentioned, "
            "and the outcome or next step agreed upon. Be concise and professional.\n\n"
            f"Transcript:\n{text}"
        ),
        max_tokens=300,
        temperature=0.3,
    )


# ── Local BART fallback ───────────────────────────────────────────────────────

def _chunk_text(text: str, max_words: int = 350) -> list[str]:
    words = text.split()
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]


def _summarize_with_local(text: str) -> str:
    model = _get_local_model()
    if len(text.split()) < 30:
        return text
    chunks = _chunk_text(text)
    summaries = []
    for chunk in chunks:
        if len(chunk.split()) < 15:
            summaries.append(chunk)
            continue
        try:
            out = model(chunk, max_length=120, min_length=25, do_sample=False, truncation=True)
            summaries.append(out[0]["summary_text"].strip())
        except Exception as e:
            logger.warning(f"Local summary chunk error: {e}")
            summaries.append(chunk[:300])
    combined = " ".join(summaries)
    if len(chunks) > 1 and len(combined.split()) > 80:
        try:
            final = model(combined, max_length=180, min_length=40, do_sample=False, truncation=True)
            return final[0]["summary_text"].strip()
        except Exception as e:
            logger.warning(f"Local summary final pass error: {e}")
    return combined


# ── Agent ─────────────────────────────────────────────────────────────────────

class SummaryAgent(BaseAgent):
    """
    Summarizes the refined transcript.

    Priority chain:
      1. Qwen2.5-14B GGUF (local, free) — if models/qwen14b/ files exist
      2. GPT-4o-mini (API)              — if OPENAI_API_KEY set in .env
      3. Local BART MEETING_SUMMARY     — always available fallback
    """

    def __init__(self):
        super().__init__("SummaryAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        from app.core.models import TranscriptionResult
        from config.settings import settings
        from app.agents.gguf_loader import is_gguf_available

        result: TranscriptionResult = input_data["transcription"]
        source_text = (getattr(result, "refined_text", None) or result.full_text).strip()

        if not source_text:
            self._log(AgentStatus.RUNNING, "No text to summarize — skipping")
            result.summary = ""
            return input_data

        word_count = len(source_text.split())
        self._log(AgentStatus.RUNNING, f"Summarizing transcript ({word_count} words)...")

        summary = ""
        try:
            if is_gguf_available():
                # ── Priority 1: GGUF (Mistral / Qwen) ──
                from app.agents.gguf_loader import get_active_model_name
                self._log(AgentStatus.RUNNING, f"Using {get_active_model_name() or 'GGUF model'} for summarization...")
                loop = asyncio.get_running_loop()
                summary = await loop.run_in_executor(None, _summarize_with_gguf, source_text)
                self._log(AgentStatus.SUCCESS,
                          f"GGUF summary complete ({len(summary.split())} words)")

            elif settings.openai_api_key.strip():
                # ── Priority 2: GPT-4o-mini ──
                self._log(AgentStatus.RUNNING, "Using GPT-4o-mini for summarization...")
                loop = asyncio.get_running_loop()
                summary = await loop.run_in_executor(
                    None, _summarize_with_gpt, source_text, settings.openai_api_key.strip()
                )
                self._log(AgentStatus.SUCCESS,
                          f"GPT summary complete ({len(summary.split())} words)")

            else:
                # ── Priority 3: Local BART ──
                self._log(AgentStatus.RUNNING, "Using local MEETING_SUMMARY model...")
                loop = asyncio.get_running_loop()
                summary = await loop.run_in_executor(None, _summarize_with_local, source_text)
                self._log(AgentStatus.SUCCESS,
                          f"Local summary complete ({len(summary.split())} words)")

        except Exception as e:
            logger.error(f"SummaryAgent error: {e}")
            self._log(AgentStatus.FAILED, f"Summary failed: {e}")
            summary = ""

        result.summary = summary
        return {**input_data, "transcription": result}

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        return kwargs
