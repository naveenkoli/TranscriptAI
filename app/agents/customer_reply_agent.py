"""Customer Reply Agent — classifies client email intent and generates contextual replies.

Intent classification:
  brochure  → client asked for brochure / catalog / product info  → HUMAN required
  demo      → client asked for a demo / presentation              → HUMAN required
  meeting   → client wants to schedule a call / meeting           → HUMAN required
  pricing   → client asked about price / quote / cost             → HUMAN required
  general   → any other business reply                            → AUTO send

Reply generation uses the last 1-3 messages from the conversation thread
stored in email_messages table for context.
"""

import re
from typing import Optional
from loguru import logger

from app.core.models import IntentCategory, HUMAN_REQUIRED_INTENTS


# ── Intent keyword map (order = priority) ────────────────────────────────────
_INTENT_KEYWORDS: list[tuple[IntentCategory, list[str]]] = [
    (IntentCategory.MEETING, [
        "schedule", "meeting", "appointment", "call with you", "speak with",
        "connect with", "set up a call", "video call", "zoom", "teams call",
        "when can we", "available for a call", "discuss further",
    ]),
    (IntentCategory.DEMO, [
        "demo", "demonstration", "show us", "can you show", "product demo",
        "live demo", "trial", "walkthrough", "see the product",
    ]),
    (IntentCategory.PRICING, [
        "price", "pricing", "quote", "quotation", "cost", "how much",
        "budget", "investment", "commercial", "license fee", "subscription",
        "what does it cost", "rate card",
    ]),
    (IntentCategory.BROCHURE, [
        "brochure", "catalog", "catalogue", "product brochure", "product catalog",
        "product details", "product information", "literature", "data sheet",
        "case study", "white paper", "pdf", "document", "materials", "send us",
        "share the", "more information", "more details", "key features",
        "capabilities", "modules", "what you offer", "your solutions",
    ]),
]


def classify_intent(body_text: str) -> IntentCategory:
    """Return the highest-priority intent detected in the email body."""
    lower = body_text.lower()
    for intent, keywords in _INTENT_KEYWORDS:
        if any(kw in lower for kw in keywords):
            return intent
    return IntentCategory.GENERAL


def requires_human(intent: IntentCategory) -> bool:
    return intent in HUMAN_REQUIRED_INTENTS


def draft_subject(client_subject: str, intent: IntentCategory) -> str:
    """Generate an appropriate reply subject line."""
    base = client_subject if client_subject.lower().startswith("re:") else f"Re: {client_subject}"
    return base


# ── LLM-based reply generation ────────────────────────────────────────────────

_SYSTEM_PROMPT = """You are a senior sales representative at Blue Chip Informatics Pvt. Ltd., a specialist ERP consulting firm. You write professional, warm, and concise email replies to client inquiries.

Writing rules:
- 120–160 words maximum
- Tone: professional, consultative, warm — never robotic or generic
- Reference the client's specific question directly
- Do NOT invent pricing, timelines, or commitments not stated in the context
- Do NOT include a subject line
- Address the recipient by name (use greeting line as given)
- Close with exactly: "Warm regards,\nSales Team\nBlue Chip Informatics Pvt. Ltd."
- Plain text only — no HTML, no markdown bullet points
"""


async def generate_reply(
    intent: IntentCategory,
    client_message: str,
    conversation_history: str,
    recipient_name: str = "",
    is_human_review: bool = False,
) -> str:
    """Generate a contextual email reply using conversation history.

    For human-review intents (brochure/demo/meeting/pricing) the reply
    acknowledges the request and sets expectation for follow-up.
    For general intent it sends a warm acknowledgment automatically.
    """
    greeting = f"Dear {recipient_name}," if recipient_name else "Dear Sir/Madam,"

    intent_instructions = {
        IntentCategory.BROCHURE: (
            "The client has asked for product information, brochure, or catalog. "
            "Thank them, confirm you will share the detailed product brochure shortly, "
            "and offer to answer specific questions about ERP modules."
        ),
        IntentCategory.DEMO:  (
            "The client is interested in a product demonstration. "
            "Thank them, confirm our team will arrange a personalized demo, "
            "and ask them to share their preferred date/time or availability."
        ),
        IntentCategory.MEETING: (
            "The client wants to schedule a meeting or call. "
            "Thank them, confirm you will arrange a call at a mutually convenient time, "
            "and invite them to share preferred slots."
        ),
        IntentCategory.PRICING: (
            "The client is asking about pricing or quotation. "
            "Thank them, confirm our team will prepare a customized proposal, "
            "and mention that pricing depends on scope — your team will reach out for requirements."
        ),
        IntentCategory.GENERAL: (
            "The client has sent a general business reply. "
            "Thank them warmly for their engagement, reference their message briefly, "
            "and offer to assist further."
        ),
    }

    context_block = f"\n\nConversation history (most recent last):\n{conversation_history}" if conversation_history.strip() else ""

    user_message = (
        f"Intent: {intent.value}\n"
        f"Instructions: {intent_instructions[intent]}\n"
        f"{context_block}\n\n"
        f"Client's latest message:\n{client_message[:1000]}\n\n"
        f"Write the reply starting with: \"{greeting}\""
    )

    text = await _try_gguf(user_message) or await _try_openai(user_message)
    if not text:
        text = _fallback_reply(recipient_name, intent)

    return text.strip()


async def _try_gguf(user_message: str) -> str:
    try:
        from app.agents.gguf_loader import gguf_chat, is_gguf_available
        if not is_gguf_available():
            return ""
        import asyncio
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: gguf_chat(_SYSTEM_PROMPT, user_message, max_tokens=350, temperature=0.4)
        )
    except Exception as e:
        logger.debug(f"CustomerReply GGUF failed: {e}")
        return ""


async def _try_openai(user_message: str) -> str:
    try:
        from config.settings import settings
        if not settings.openai_api_key:
            return ""
        import httpx
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user",   "content": user_message},
                    ],
                    "max_tokens": 350,
                    "temperature": 0.4,
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.debug(f"CustomerReply OpenAI failed: {e}")
        return ""


def _fallback_reply(recipient_name: str, intent: IntentCategory) -> str:
    greeting = f"Dear {recipient_name}," if recipient_name else "Dear Sir/Madam,"
    if intent == IntentCategory.BROCHURE:
        body = (
            "Thank you for your interest in Blue Chip Informatics' ERP solutions. "
            "We have noted your request for our product brochure and detailed information. "
            "Our team will share the relevant documentation shortly, covering our full range of ERP modules "
            "including modules for Finance, HR, Manufacturing, and Supply Chain. "
            "Please feel free to reach us at mktg@bcinformatics.com for any immediate queries."
        )
    elif intent == IntentCategory.DEMO:
        body = (
            "Thank you for your interest in a product demonstration. "
            "We would be delighted to arrange a personalized walkthrough of our ERP solutions. "
            "Our team will contact you shortly to schedule a demo at your convenience. "
            "Please share your preferred dates and times and we will confirm promptly."
        )
    elif intent == IntentCategory.MEETING:
        body = (
            "Thank you for reaching out and expressing interest in connecting with our team. "
            "We would be glad to schedule a call at your convenience. "
            "Our representative will contact you to confirm a suitable date and time. "
            "Alternatively, please share your availability and we will arrange accordingly."
        )
    elif intent == IntentCategory.PRICING:
        body = (
            "Thank you for your enquiry regarding pricing. "
            "Our commercial proposals are tailored to each client's specific requirements and scope. "
            "Our team will prepare a customized proposal for you and reach out shortly. "
            "To ensure accuracy, we may need a brief discussion to understand your needs."
        )
    else:
        body = (
            "Thank you for your message and continued interest in Blue Chip Informatics. "
            "We appreciate your engagement and our team will follow up with you shortly. "
            "Please do not hesitate to reach us at mktg@bcinformatics.com for any urgent queries."
        )

    return (
        f"{greeting}\n\n{body}\n\n"
        "Warm regards,\nSales Team\nBlue Chip Informatics Pvt. Ltd."
    )
