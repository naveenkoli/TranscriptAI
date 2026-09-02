"""Microsoft Graph API email sender for TranscriptAI."""

import asyncio
import re
import base64
import io
from pathlib import Path

import httpx
from loguru import logger

_STATIC_IMAGES = Path(__file__).parent / "static" / "images"
_SEND_BANNER_CACHE: str = ""   # module-level cache for the compressed banner data URI

# Threshold: base64 strings longer than this are the banner (logo is ~2 KB; banner PNG is ~2.4 MB).
_LARGE_B64_THRESHOLD = 50_000


def _build_send_banner_uri() -> str:
    """
    Return a compact base64 JPEG data URI for the banner suitable for email delivery.

    Prefers an existing email_banner.jpg; if absent, creates one from the PNG
    using Pillow (resized to 620 px wide, JPEG quality 80 → typically < 40 KB).
    """
    # 1. Use existing JPG if available
    jpg_path = _STATIC_IMAGES / "email_banner.jpg"
    if jpg_path.exists():
        data = base64.b64encode(jpg_path.read_bytes()).decode()
        logger.info(f"Send banner: using existing JPG ({jpg_path.stat().st_size:,} bytes)")
        return f"data:image/jpeg;base64,{data}"

    # 2. Create from PNG using Pillow
    png_path = _STATIC_IMAGES / "email_banner.png"
    if not png_path.exists():
        logger.warning("No banner image found — email will use fallback header")
        return ""

    try:
        from PIL import Image
        with Image.open(png_path) as img:
            img = img.convert("RGB")
            # Resize to email width (620 px) while keeping aspect ratio
            target_w = 620
            w, h = img.size
            target_h = int(h * target_w / w)
            img = img.resize((target_w, target_h), Image.LANCZOS)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=80, optimize=True)
            jpeg_bytes = buf.getvalue()

        # Cache the generated JPEG to disk for next time
        try:
            jpg_path.write_bytes(jpeg_bytes)
            logger.info(f"Generated email_banner.jpg: {len(jpeg_bytes):,} bytes")
        except Exception as e:
            logger.warning(f"Could not cache email_banner.jpg: {e}")

        data = base64.b64encode(jpeg_bytes).decode()
        return f"data:image/jpeg;base64,{data}"

    except Exception as e:
        logger.error(f"Could not create JPEG banner: {e}")
        return ""


def _compress_html_for_send(html: str) -> str:
    """
    Replace the large PNG banner base64 blob with a compact JPEG so the sent
    email body stays well within email-server size limits.

    Gmail clips at 102 KB; Exchange silently strips oversized HTML bodies.
    After compression the email is typically < 100 KB.
    The browser preview is unaffected — this only runs at send time.
    """
    if len(html) < 200_000:
        return html  # already small, nothing to do

    global _SEND_BANNER_CACHE
    if not _SEND_BANNER_CACHE:
        _SEND_BANNER_CACHE = _build_send_banner_uri()

    if not _SEND_BANNER_CACHE:
        logger.warning("No compressed banner available — sending large HTML as-is")
        return html

    replaced = False

    def _swap(m: re.Match) -> str:
        nonlocal replaced
        b64_data = m.group(1)
        if not replaced and len(b64_data) > _LARGE_B64_THRESHOLD:
            replaced = True
            return _SEND_BANNER_CACHE
        return m.group(0)  # keep small images (logo etc.) unchanged

    compressed = re.sub(
        r'data:image/[a-zA-Z]+;base64,([A-Za-z0-9+/=]+)',
        _swap,
        html,
    )
    logger.info(
        f"Email compressed: {len(html):,} → {len(compressed):,} bytes "
        f"({len(compressed)/1024:.0f} KB)"
    )
    return compressed


async def _get_sent_message_info(token: str, sender_email: str, subject: str) -> dict:
    """Query sentItems to get the conversationId of the most recently sent message.

    Graph's /sendMail returns 202 with no body, so we fetch sentItems after a short
    delay and match on subject to retrieve the thread ID needed for reply tracking.
    """
    await asyncio.sleep(2)  # give Graph time to index the sent item
    url = f"https://graph.microsoft.com/v1.0/users/{sender_email}/mailFolders/sentitems/messages"
    headers = {"Authorization": f"Bearer {token}"}
    params = {
        "$top": "5",
        "$orderby": "sentDateTime desc",
        "$select": "id,conversationId,subject",
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code == 200:
                messages = resp.json().get("value", [])
                for msg in messages:
                    if msg.get("subject", "").strip() == subject.strip():
                        return {
                            "graph_id": msg.get("id", ""),
                            "conversation_id": msg.get("conversationId", ""),
                        }
                if messages:
                    return {
                        "graph_id": messages[0].get("id", ""),
                        "conversation_id": messages[0].get("conversationId", ""),
                    }
    except Exception as e:
        logger.warning(f"Could not fetch sent message info: {e}")
    return {"graph_id": "", "conversation_id": ""}


async def _get_access_token(client_id: str, client_secret: str, tenant_id: str) -> str:
    """Obtain OAuth2 access token via client credentials flow."""
    url = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(url, data={
            "grant_type":    "client_credentials",
            "client_id":     client_id,
            "client_secret": client_secret,
            "scope":         "https://graph.microsoft.com/.default",
        })
        resp.raise_for_status()
        return resp.json()["access_token"]


async def send_email_via_graph(
    to_address: str,
    subject: str,
    html_body: str,
    sender_email: str,
    client_id: str,
    client_secret: str,
    tenant_id: str,
    attachments: list[dict] | None = None,
) -> dict:
    """
    attachments: list of {"name": str, "content_bytes": bytes, "content_type": str}
    e.g. [{"name": "brochure.pdf", "content_bytes": b"...", "content_type": "application/pdf"}]
    """
    """Send email via Microsoft Graph API.

    Compresses the HTML (PNG banner → compact JPEG) before sending to ensure
    the email body is within email-server size limits.

    Returns {"success": True, "message": ...} or {"success": False, "error": ...}.
    """
    send_html = _compress_html_for_send(html_body)
    logger.info(
        f"Sending to {to_address}, final body: {len(send_html):,} bytes "
        f"({len(send_html)/1024:.0f} KB)"
    )

    try:
        token = await _get_access_token(client_id, client_secret, tenant_id)
    except Exception as e:
        logger.error(f"Graph auth failed: {e}")
        return {"success": False, "error": f"Authentication failed: {e}"}

    url = f"https://graph.microsoft.com/v1.0/users/{sender_email}/sendMail"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type":  "application/json",
    }
    message: dict = {
        "subject": subject,
        "body": {"contentType": "HTML", "content": send_html},
        "toRecipients": [{"emailAddress": {"address": to_address}}],
    }

    if attachments:
        message["attachments"] = [
            {
                "@odata.type":  "#microsoft.graph.fileAttachment",
                "name":         att["name"],
                "contentType":  att.get("content_type", "application/octet-stream"),
                "contentBytes": base64.b64encode(att["content_bytes"]).decode(),
            }
            for att in attachments
            if att.get("content_bytes") and att.get("name")
        ]

    payload = {"message": message, "saveToSentItems": True}
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 202:
                logger.info(f"Email sent successfully to {to_address}")
                msg_info = await _get_sent_message_info(token, sender_email, subject)
                return {
                    "success": True,
                    "message": f"Email sent to {to_address}",
                    "conversation_id": msg_info.get("conversation_id", ""),
                    "graph_message_id": msg_info.get("graph_id", ""),
                }
            detail = resp.json().get("error", {}).get("message", resp.text[:300])
            logger.error(f"Graph API {resp.status_code}: {detail}")
            return {"success": False, "error": f"Graph API error: {detail}"}
    except Exception as e:
        logger.error(f"Graph send failed: {e}")
        return {"success": False, "error": str(e)}
