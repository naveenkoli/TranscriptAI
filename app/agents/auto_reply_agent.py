"""Auto-reply agent — generates warm professional acknowledgments for client email replies."""

import re
from loguru import logger


_SYSTEM_PROMPT = """You are a professional sales assistant for Blue Chip Informatics Pvt. Ltd., a leading ERP consulting firm.

A client has replied to a sales outreach email. Write a brief, warm, professional auto-acknowledgment (100-130 words).

Rules:
- Open with the provided greeting line exactly as given
- Thank them for their response and interest
- Acknowledge their specific request (ERP modules info, product brochure, demo, pricing, meeting, etc.)
- Assure them our sales team will personally reach out within 1-2 business days
- If they asked about ERP modules or product details, mention we will share the product brochure
- If they asked for a meeting or demo, confirm we will schedule it
- Keep tone: professional, warm, reassuring
- Close with exactly: "Warm regards,\nSales Team\nBlue Chip Informatics Pvt. Ltd."
- Plain text only — no HTML, no markdown, no bullet points
- Do NOT make specific pricing or timeline commitments beyond "1-2 business days"
"""


async def generate_auto_reply(
    reply_subject: str,
    reply_body: str,
    recipient_name: str = "",
) -> str:
    """Generate a professional auto-reply for an incoming client email.

    Returns plain text email body ready to pass into build_html_email().
    """
    greeting = f"Dear {recipient_name}," if recipient_name else "Dear Sir/Madam,"

    user_message = (
        f"Client Reply:\nSubject: {reply_subject}\nMessage:\n{reply_body[:1500]}\n\n"
        f"Write the auto-acknowledgment starting with: \"{greeting}\""
    )

    text = await _try_gguf(user_message) or await _try_openai(user_message)
    if not text:
        text = _fallback_reply(recipient_name, reply_subject)

    return text.strip()


async def _try_gguf(user_message: str) -> str:
    try:
        from app.agents.gguf_loader import gguf_chat, is_gguf_available
        if not is_gguf_available():
            return ""
        return gguf_chat(_SYSTEM_PROMPT, user_message, max_tokens=300, temperature=0.7)
    except Exception as e:
        logger.debug(f"AutoReply GGUF failed: {e}")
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
                    "max_tokens": 300,
                    "temperature": 0.7,
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.debug(f"AutoReply OpenAI failed: {e}")
        return ""


def _fallback_reply(recipient_name: str, reply_subject: str) -> str:
    greeting = f"Dear {recipient_name}," if recipient_name else "Dear Sir/Madam,"
    return (
        f"{greeting}\n\n"
        "Thank you for your response and interest in our ERP solutions.\n\n"
        "We have received your message and our sales team will personally get in touch with you "
        "within 1-2 business days with the detailed information you have requested. "
        "We will also share our product brochure highlighting the ERP modules and features most "
        "relevant to your organization.\n\n"
        "Should you have any urgent queries, please feel free to reach us at "
        "mktg@bcinformatics.com or call +91 7899774088.\n\n"
        "We look forward to connecting with you.\n\n"
        "Warm regards,\nSales Team\nBlue Chip Informatics Pvt. Ltd."
    )
