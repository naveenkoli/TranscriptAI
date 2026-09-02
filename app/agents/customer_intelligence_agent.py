"""Customer Intelligence Agent — classifies new vs existing customers and maps opportunities."""

import re
from pathlib import Path
from typing import Optional, Tuple
from loguru import logger

from app.db.database import db_manager


# Keyword → BCI opportunity name mapping (order matters: more specific first)
_KEYWORD_MAP = [
    (["syteline", "sytle line", "sy te line"],           "Syteline"),
    (["infor ln", " ln erp", "ln module"],               "LN"),
    (["humanet", "huma net", "hrms", "payroll", "hr software"], "Humanet"),
    (["microsoft", "dynamics 365", "azure", "ms 365",
      "office 365", "teams"],                            "Microsoft"),
    (["artificial intelligence", " ai ", "machine learning",
      "automation", "generative ai", "genai", "llm",
      "chatbot", "predictive"],                          "Artificial Intelligence"),
    (["dedicated support", "managed service", "dedicated team",
      "dedicated resource"],                             "Dedicated"),
]

# Cross-sell priority: if customer has X, suggest Y next
_CROSS_SELL = {
    "Syteline":              "Artificial Intelligence",
    "LN":                    "Artificial Intelligence",
    "Microsoft":             "Humanet",
    "Humanet":               "Microsoft",
    "Artificial Intelligence": "Syteline",
    "Dedicated":             "Syteline",
}


def parse_phones_from_filename(filename: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Extract rep and client phone numbers from call recording filenames.
    Expected format: 2026-05-11_13_23_36_from_17324262490_to_15197425851_UUID
    Returns (from_number, to_number).
    """
    stem = Path(filename).stem
    from_match = re.search(r'from_(\d{7,})', stem)
    to_match   = re.search(r'to_(\d{7,})',   stem)
    return (
        from_match.group(1) if from_match else None,
        to_match.group(1)   if to_match   else None,
    )


def detect_opportunity(text: str) -> Optional[str]:
    """Keyword-match the call text against BCI's opportunity catalog."""
    lower = text.lower()
    for keywords, opportunity in _KEYWORD_MAP:
        if any(kw in lower for kw in keywords):
            return opportunity
    return None


def suggest_next_pitch(existing_opportunity_names: list) -> Optional[str]:
    """
    Recommend the next BCI service to pitch.
    Priority: cross-sell based on what they already have,
    then fall back to highest-volume product (Syteline).
    """
    all_opps = ["Syteline", "LN", "Microsoft", "Artificial Intelligence", "Humanet", "Dedicated"]
    existing = set(existing_opportunity_names)
    missing  = [o for o in all_opps if o not in existing]

    if not missing:
        return None

    for owned in existing:
        suggestion = _CROSS_SELL.get(owned)
        if suggestion and suggestion in missing:
            return suggestion

    return missing[0]


class CustomerIntelligenceAgent:
    """
    Post-transcription agent that:
    1. Parses the call recording filename to extract phone numbers.
    2. Classifies the caller as new or existing based on phone lookup.
    3. Detects which BCI opportunity was discussed from the transcript.
    4. Auto-links the opportunity to the contact record.
    5. Generates a next-pitch recommendation.
    """

    async def process_call(
        self,
        filename: str,
        transcription_id: int,
        company_name: str = "",
        contact_name: str  = "",
        caller_name: str   = "",
        summary: str       = "",
        full_text: str     = "",
    ) -> dict:
        rep_phone, client_phone = parse_phones_from_filename(filename)

        if not client_phone:
            logger.warning(f"CustomerIntelligence: no phone in filename '{filename}'")
            return {
                "customer_type":        "unknown",
                "contact_id":           None,
                "discussed_opportunity": None,
                "next_pitch":           None,
            }

        search_text = f"{summary} {full_text}"
        discussed_opp = detect_opportunity(search_text)

        existing = await db_manager.get_contact_by_phone(client_phone)

        if existing:
            contact_id    = existing["id"]
            customer_type = "existing"
            await db_manager.update_contact_call(
                phone_number=client_phone,
                company_name=company_name,
                contact_name=contact_name,
                caller_name=caller_name,
            )
            logger.info(
                f"CustomerIntelligence: existing contact #{contact_id} "
                f"({client_phone}) — call #{existing['total_calls'] + 1}"
            )
        else:
            customer_type = "new"
            contact_id = await db_manager.upsert_contact(
                phone_number=client_phone,
                company_name=company_name,
                contact_name=contact_name,
                customer_type="new",
                assigned_rep=caller_name,
            )
            logger.info(
                f"CustomerIntelligence: new contact #{contact_id} "
                f"({client_phone}) created"
            )

        # Auto-link discussed opportunity
        if discussed_opp:
            opp = await db_manager.get_opportunity_by_name(discussed_opp)
            if opp:
                status = "active" if customer_type == "existing" else "prospect"
                await db_manager.link_contact_opportunity(
                    contact_id=contact_id,
                    opportunity_id=opp["id"],
                    status=status,
                )
                logger.info(
                    f"CustomerIntelligence: linked '{discussed_opp}' "
                    f"({status}) to contact #{contact_id}"
                )

        # Compute next-pitch suggestion
        detail = await db_manager.get_contact_detail(contact_id)
        existing_opp_names = [o["name"] for o in detail.get("opportunities", [])]
        next_pitch = suggest_next_pitch(existing_opp_names)

        # Link transcription → contact
        await db_manager.link_transcription_to_contact(transcription_id, contact_id)

        return {
            "customer_type":         customer_type,
            "contact_id":            contact_id,
            "client_phone":          client_phone,
            "rep_phone":             rep_phone,
            "discussed_opportunity": discussed_opp,
            "next_pitch":            next_pitch,
        }


customer_intelligence_agent = CustomerIntelligenceAgent()
