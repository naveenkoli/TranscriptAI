"""Email Monitor Service — polls inbox, classifies intent, routes to auto-send or human review.

Flow per inbound message:
  1. Dedupe by graph_message_id (skip if already stored).
  2. Match conversationId against tracked sent_emails (we only reply inside threads WE started).
  3. Store inbound message in email_messages table.
  4. Classify intent: brochure | demo | meeting | pricing → HUMAN | general → AUTO.
  5a. AUTO:   generate reply with history context → send immediately → store outbound.
  5b. HUMAN:  generate draft with history context → save to reply_drafts (pending_review)
              → create notification for rep review in UI.
  6. Mark inbox message as read.
"""

import asyncio
import re
from datetime import datetime, timezone
from loguru import logger

import httpx

from config.settings import settings
from app.db.database import db_manager
from app.email_sender import _get_access_token, send_email_via_graph
from app.agents.customer_reply_agent import classify_intent, requires_human, generate_reply, draft_subject
from app.email_template import build_html_email

POLL_INTERVAL = 120  # seconds


class EmailMonitorService:
    def __init__(self):
        self._running  = False
        self._task: asyncio.Task | None = None
        self._last_check: str = ""

    def start(self):
        if self._task and not self._task.done():
            return
        if not all([settings.graph_client_id, settings.graph_client_secret,
                    settings.graph_tenant_id, settings.graph_user_email]):
            logger.warning("Email monitor disabled: Graph credentials not configured")
            return
        self._running    = True
        self._last_check = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._task       = asyncio.create_task(self._poll_loop())
        logger.info(f"Email monitor started — polling every {POLL_INTERVAL}s")

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
        logger.info("Email monitor stopped")

    # ── Polling loop ──────────────────────────────────────────────────────────

    async def _poll_loop(self):
        while self._running:
            try:
                await self._check_inbox()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Email monitor poll error: {e}")
            await asyncio.sleep(POLL_INTERVAL)

    async def _check_inbox(self):
        try:
            token = await _get_access_token(
                settings.graph_client_id,
                settings.graph_client_secret,
                settings.graph_tenant_id,
            )
        except Exception as e:
            logger.warning(f"Email monitor: auth failed: {e}")
            return

        messages = await self._fetch_unread(token)
        if messages:
            logger.info(f"Email monitor: {len(messages)} new unread message(s)")
        for msg in messages:
            await self._handle_message(msg, token)

    # ── Inbox fetch ───────────────────────────────────────────────────────────

    async def _fetch_unread(self, token: str) -> list:
        url = (
            f"https://graph.microsoft.com/v1.0/users/{settings.graph_user_email}"
            "/mailFolders/inbox/messages"
        )
        params = {
            "$filter":  f"isRead eq false and receivedDateTime gt {self._last_check}",
            "$select":  "id,subject,from,receivedDateTime,conversationId,body,bodyPreview,toRecipients",
            "$top":     "20",
            "$orderby": "receivedDateTime asc",
        }
        headers = {"Authorization": f"Bearer {token}"}
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(url, headers=headers, params=params)
                if resp.status_code == 200:
                    return resp.json().get("value", [])
                logger.warning(f"Email monitor: inbox fetch {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            logger.warning(f"Email monitor: fetch error: {e}")
        return []

    # ── Per-message handler ───────────────────────────────────────────────────

    async def _handle_message(self, msg: dict, token: str):
        graph_msg_id   = msg.get("id", "")
        conversation_id = msg.get("conversationId", "")
        subject        = msg.get("subject", "")
        received_at    = msg.get("receivedDateTime", "")
        sender_info    = msg.get("from", {}).get("emailAddress", {})
        sender_email   = sender_info.get("address", "")
        sender_name    = sender_info.get("name", "")

        # Advance watermark
        if received_at:
            self._last_check = received_at

        # ── Dedupe: already processed? ────────────────────────────────────────
        existing = await db_manager.get_email_message_by_graph_id(graph_msg_id)
        if existing:
            logger.debug(f"Email monitor: already processed {graph_msg_id[:20]}… — skip")
            return

        # ── Only reply inside threads WE started ──────────────────────────────
        sent_email = await db_manager.find_sent_email_by_conversation(conversation_id)
        if not sent_email:
            logger.debug(f"Email monitor: unknown conversation {conversation_id[:20]}… — ignore")
            await self._mark_read(graph_msg_id, token)
            return

        # ── Extract plain body ────────────────────────────────────────────────
        raw_body = msg.get("body", {}).get("content", "") or msg.get("bodyPreview", "")
        plain_body = re.sub(r"<[^>]+>", " ", raw_body)
        plain_body = re.sub(r"\s+", " ", plain_body).strip()

        # ── Resolve contact_id ────────────────────────────────────────────────
        contact_id = await db_manager.get_contact_id_for_sent_email(sent_email)

        # ── Store inbound message ─────────────────────────────────────────────
        intent      = classify_intent(plain_body)
        inbound_id  = await db_manager.save_email_message(
            conversation_id  = conversation_id,
            direction        = "inbound",
            from_address     = sender_email,
            from_name        = sender_name,
            to_address       = settings.graph_user_email,
            subject          = subject,
            body_text        = plain_body,
            graph_message_id = graph_msg_id,
            sent_email_id    = sent_email["id"],
            contact_id       = contact_id,
            intent_category  = intent.value,
        )

        logger.info(
            f"Email monitor: [{intent.value.upper()}] from {sender_email} — "
            f"{'HUMAN REVIEW' if requires_human(intent) else 'AUTO SEND'}"
        )

        # ── Load conversation history for LLM context ─────────────────────────
        history = await db_manager.get_thread_history_for_prompt(conversation_id, limit=3)

        recipient_name = sender_name or sent_email.get("recipient_name", "")
        re_subject     = draft_subject(subject, intent)

        if requires_human(intent):
            await self._handle_human_review(
                intent=intent,
                plain_body=plain_body,
                history=history,
                recipient_name=recipient_name,
                recipient_email=sender_email,
                re_subject=re_subject,
                conversation_id=conversation_id,
                sent_email=sent_email,
                contact_id=contact_id,
                inbound_id=inbound_id,
            )
        else:
            await self._handle_auto_send(
                intent=intent,
                plain_body=plain_body,
                history=history,
                recipient_name=recipient_name,
                recipient_email=sender_email,
                re_subject=re_subject,
                conversation_id=conversation_id,
                sent_email=sent_email,
                contact_id=contact_id,
            )

        await self._mark_read(graph_msg_id, token)

    # ── Auto-send path ────────────────────────────────────────────────────────

    async def _handle_auto_send(
        self, intent, plain_body, history, recipient_name, recipient_email,
        re_subject, conversation_id, sent_email, contact_id,
    ):
        reply_text = await generate_reply(
            intent=intent,
            client_message=plain_body,
            conversation_history=history,
            recipient_name=recipient_name,
            is_human_review=False,
        )

        import json
        context     = json.loads(sent_email.get("context_json") or "{}")
        email_html  = build_html_email(
            body_text=reply_text,
            recipient_name=recipient_name,
            customer_company=context.get("customer_company", ""),
            caller_name=context.get("caller_name", "Sales Team"),
            is_followup=False,
            cta_text="Reply to this email",
            cta_url=f"mailto:{settings.graph_user_email}",
        )

        send_result = await send_email_via_graph(
            to_address    = recipient_email,
            subject       = re_subject,
            html_body     = email_html,
            sender_email  = settings.graph_user_email,
            client_id     = settings.graph_client_id,
            client_secret = settings.graph_client_secret,
            tenant_id     = settings.graph_tenant_id,
        )

        if send_result.get("success"):
            # Store outbound in thread
            await db_manager.save_email_message(
                conversation_id  = conversation_id,
                direction        = "outbound",
                from_address     = settings.graph_user_email,
                from_name        = "Blue Chip Informatics",
                to_address       = recipient_email,
                subject          = re_subject,
                body_text        = reply_text,
                graph_message_id = send_result.get("graph_message_id", ""),
                sent_email_id    = sent_email["id"],
                contact_id       = contact_id,
                is_auto_reply    = 1,
                intent_category  = intent.value,
            )
            await db_manager.mark_auto_reply_sent(sent_email["id"], replied_from=recipient_email)

            # Create notification
            await db_manager.create_notification(
                type=         "auto_sent",
                title=        f"Auto-reply sent to {recipient_name or recipient_email}",
                message=      f"Intent: {intent.value} — reply sent automatically.",
                conversation_id= conversation_id,
                contact_id=   contact_id,
            )
            logger.info(f"Email monitor: auto-reply sent to {recipient_email}")
        else:
            logger.error(f"Email monitor: auto-send failed: {send_result.get('error')}")

    # ── Human-review path ─────────────────────────────────────────────────────

    async def _handle_human_review(
        self, intent, plain_body, history, recipient_name, recipient_email,
        re_subject, conversation_id, sent_email, contact_id, inbound_id,
    ):
        # Check if a pending draft already exists for this thread (don't double-create)
        existing_draft = await db_manager.get_pending_draft_by_conversation(conversation_id)
        if existing_draft:
            logger.info(f"Email monitor: pending draft already exists for {conversation_id[:20]}… — skip")
            return

        draft_text = await generate_reply(
            intent=intent,
            client_message=plain_body,
            conversation_history=history,
            recipient_name=recipient_name,
            is_human_review=True,
        )

        draft_id = await db_manager.create_reply_draft(
            conversation_id  = conversation_id,
            intent_category  = intent.value,
            recipient_email  = recipient_email,
            recipient_name   = recipient_name,
            draft_subject    = re_subject,
            draft_body       = draft_text,
            client_message   = plain_body,
            sent_email_id    = sent_email["id"],
            contact_id       = contact_id,
            trigger_message_id= inbound_id,
            requires_human   = 1,
            status           = "pending_review",
        )

        intent_labels = {
            "brochure": "Brochure / Catalog requested",
            "demo":     "Demo requested",
            "meeting":  "Meeting requested",
            "pricing":  "Pricing / Quote requested",
        }
        label = intent_labels.get(intent.value, intent.value.title())

        notif_id = await db_manager.create_notification(
            type=          "review_needed",
            title=         f"Review needed — {label}",
            message=       f"{recipient_name or recipient_email} replied. Your action is required before sending.",
            conversation_id= conversation_id,
            draft_id=      draft_id,
            contact_id=    contact_id,
        )

        logger.info(
            f"Email monitor: draft #{draft_id} created for {recipient_email} "
            f"[{intent.value}] — notification #{notif_id}"
        )

    # ── Mark inbox message as read ────────────────────────────────────────────

    async def _mark_read(self, msg_id: str, token: str):
        if not msg_id:
            return
        url = f"https://graph.microsoft.com/v1.0/users/{settings.graph_user_email}/messages/{msg_id}"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.patch(url, headers=headers, json={"isRead": True})
        except Exception as e:
            logger.debug(f"Email monitor: mark-read failed: {e}")


email_monitor = EmailMonitorService()
