"""
Client Identification Service
==============================
After a transcription is saved, this service:
  1. Looks up the phone number in the contacts table
  2. Returns whether the caller is an existing client or new lead
  3. Fetches their current opportunities and suggests upsell opportunities
  4. Provides context for email generation
"""

import re
from typing import Optional
from loguru import logger

# Cross-sell priority map: if client has key, suggest value first
_CROSS_SELL_MAP = {
    "Syteline":                "Artificial Intelligence",
    "LN":                      "Artificial Intelligence",
    "Microsoft":               "Humanet",
    "Humanet":                 "Microsoft",
    "Artificial Intelligence": "Syteline",
    "Dedicated":               "Syteline",
}

_ALL_OPPORTUNITIES = [
    "Artificial Intelligence", "Humanet", "LN",
    "Microsoft", "Syteline", "Dedicated"
]


def _extract_phone_from_text(text: str) -> Optional[str]:
    """Try to pull an Indian mobile number from free text."""
    if not text:
        return None
    # Match 10-digit Indian mobile numbers (with optional country code)
    patterns = [
        r'\b(?:\+91|91)?[6-9]\d{9}\b',   # +91XXXXXXXXXX or 91XXXXXXXXXX or XXXXXXXXXX
        r'\b[6-9]\d{4}[\s\-]?\d{5}\b',   # XXXXX XXXXX format
    ]
    for pat in patterns:
        m = re.search(pat, text.replace(' ', '').replace('-', ''))
        if m:
            # Normalize to 10 digits
            raw = re.sub(r'[^\d]', '', m.group())
            if raw.startswith('91') and len(raw) == 12:
                raw = raw[2:]
            return raw
    return None


def _suggest_upsell(existing_opp_names: list) -> Optional[str]:
    """Return the best upsell suggestion given what the client already has."""
    missing = [o for o in _ALL_OPPORTUNITIES if o not in existing_opp_names]
    if not missing:
        return None
    for owned in existing_opp_names:
        suggestion = _CROSS_SELL_MAP.get(owned)
        if suggestion and suggestion in missing:
            return suggestion
    return missing[0]


def _parse_phones_from_filename(filename: str) -> tuple[Optional[str], Optional[str]]:
    """Extract sender and receiver phone numbers from call recording filenames."""
    if not filename:
        return None, None
    from pathlib import Path
    stem = Path(filename).stem
    from_match = re.search(r'from_(\d{7,})', stem)
    to_match   = re.search(r'to_(\d{7,})',   stem)
    return (
        from_match.group(1) if from_match else None,
        to_match.group(1)   if to_match   else None,
    )


async def identify_contact(
    phone_number: Optional[str],
    company_name: Optional[str],
    summary_text: Optional[str],
    db_manager,
    filename: Optional[str] = None,
) -> dict:
    """
    Identify a contact from the given phone, company, summary text, or filename.

    Returns a dict:
      {
        "status":       "existing" | "new_lead" | "unknown",
        "contact":      dict | None,
        "opportunities": list,        # current opportunities (existing clients)
        "upsell":       str | None,   # best opportunity to pitch next
        "email_context": dict,        # ready-to-use context for email gen
      }
    """
    phone = None
    contact = None

    # 1. First, check if the filename contains phone numbers and look them up
    if filename:
        from_phone, to_phone = _parse_phones_from_filename(filename)
        for p in [from_phone, to_phone]:
            if p:
                contact = await db_manager.get_contact_by_phone(p)
                if contact:
                    phone = p
                    break
        # If neither is in DB, fall back to using recipient or sender number
        if not contact:
            if to_phone and to_phone != "17324262490":
                phone = to_phone
            elif from_phone:
                phone = from_phone

    # 2. Use explicit phone if provided
    if not contact and phone_number:
        phone = re.sub(r'[^\d]', '', str(phone_number))
        if phone.startswith('91') and len(phone) == 12:
            phone = phone[2:]

    # 3. Try to extract phone from summary
    if not contact and not phone and summary_text:
        phone = _extract_phone_from_text(summary_text)

    # 4. Look up by phone if we have one and haven't found a contact yet
    if not contact and phone:
        contact = await db_manager.get_contact_by_phone(phone)

    # 5. Fall back to company name lookup if no phone match
    if not contact and company_name:
        contact = await db_manager.get_contact_by_company(company_name)

    if not contact:
        return {
            "status":        "unknown",
            "contact":       None,
            "opportunities": [],
            "upsell":        None,
            "email_context": {},
        }

    # 5. Fetch full detail (opportunities + call history)
    detail = await db_manager.get_contact_detail(contact["id"])
    opps   = detail.get("opportunities", [])
    opp_names = [o["name"] for o in opps]
    upsell    = _suggest_upsell(opp_names)

    is_existing = contact.get("customer_type") == "existing"
    status = "existing" if is_existing else "new_lead"

    email_context = {
        "contact_id":       contact["id"],
        "contact_name":     contact.get("contact_name", ""),
        "company_name":     contact.get("company_name", ""),
        "phone_number":     contact.get("phone_number", ""),
        "email":            contact.get("email", ""),
        "assigned_rep":     contact.get("assigned_rep", ""),
        "customer_type":    status,
        "current_products": opp_names,
        "upsell_product":   upsell,
        "total_calls":      contact.get("total_calls", 0),
    }

    logger.info(
        f"Client identified: {contact.get('company_name')} | "
        f"status={status} | opps={opp_names} | upsell={upsell}"
    )

    return {
        "status":        status,
        "contact":       contact,
        "opportunities": opps,
        "upsell":        upsell,
        "email_context": email_context,
    }
