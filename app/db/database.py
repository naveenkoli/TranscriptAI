"""SQLite + JSON database manager for TranscriptAI."""

import aiosqlite
import json
from pathlib import Path
from datetime import datetime
from typing import List, Optional
from loguru import logger

# BCI's own company names — strip from customer_company in all outbound data
_BCI_OWN_NAMES = frozenset({
    "blue chip informatics",
    "blue chip informatics pvt. ltd.",
    "blue chip informatics pvt ltd",
    "blue chip informatics private limited",
    "bluechip informatics",
    "blue chip",
    "bci",
})


def _normalize_company(val) -> str:
    """Return empty string when the stored company is BCI itself (LLM hallucination)."""
    if not val:
        return ""
    return "" if str(val).strip().lower() in _BCI_OWN_NAMES else str(val)

from config.settings import settings
from app.core.models import TranscriptionResult, TranscriptionSegment, TranscriptionListItem


class DatabaseManager:
    def __init__(self):
        self.db_path = settings.db_path
        self.export_path = settings.export_path

    async def initialize(self):
        """Create tables if they don't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS transcriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    language TEXT DEFAULT 'en',
                    duration REAL DEFAULT 0.0,
                    full_text TEXT DEFAULT '',
                    avg_confidence REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT (datetime('now')),
                    processing_time REAL DEFAULT 0.0,
                    model_used TEXT DEFAULT 'large-v3',
                    status TEXT DEFAULT 'completed',
                    refined_text TEXT DEFAULT NULL,
                    summary TEXT DEFAULT NULL,
                    sentiment TEXT DEFAULT NULL,
                    sentiment_score REAL DEFAULT NULL,
                    flagged_for_review INTEGER DEFAULT 0
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transcription_id INTEGER NOT NULL,
                    segment_index INTEGER NOT NULL,
                    start_time REAL NOT NULL,
                    end_time REAL NOT NULL,
                    text TEXT NOT NULL,
                    confidence REAL DEFAULT 0.0,
                    words_json TEXT DEFAULT '[]',
                    FOREIGN KEY (transcription_id) REFERENCES transcriptions(id) ON DELETE CASCADE
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS pipeline_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    agent_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT DEFAULT '',
                    retry_count INTEGER DEFAULT 0,
                    details_json TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_segments_transcription
                ON segments(transcription_id)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_logs_job
                ON pipeline_logs(job_id)
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sent_emails (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transcription_id INTEGER,
                    recipient_email TEXT NOT NULL,
                    recipient_name TEXT DEFAULT '',
                    subject TEXT DEFAULT '',
                    sent_at TEXT DEFAULT (datetime('now')),
                    conversation_id TEXT DEFAULT '',
                    graph_message_id TEXT DEFAULT '',
                    context_json TEXT DEFAULT '{}',
                    auto_reply_sent INTEGER DEFAULT 0,
                    auto_reply_at TEXT DEFAULT NULL,
                    replied_from TEXT DEFAULT ''
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_sent_emails_conversation
                ON sent_emails(conversation_id)
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'rep',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS opportunities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT DEFAULT '',
                    assigned_rep TEXT DEFAULT '',
                    color TEXT DEFAULT '#4F46E5',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone_number TEXT NOT NULL UNIQUE,
                    company_name TEXT DEFAULT '',
                    contact_name TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    customer_type TEXT DEFAULT 'new',
                    first_call_date TEXT DEFAULT NULL,
                    last_call_date TEXT DEFAULT NULL,
                    assigned_rep TEXT DEFAULT '',
                    total_calls INTEGER DEFAULT 0,
                    notes TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS contact_opportunities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contact_id INTEGER NOT NULL,
                    opportunity_id INTEGER NOT NULL,
                    status TEXT DEFAULT 'prospect',
                    notes TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (contact_id) REFERENCES contacts(id) ON DELETE CASCADE,
                    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id),
                    UNIQUE(contact_id, opportunity_id)
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_contacts_phone
                ON contacts(phone_number)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_contact_opps_contact
                ON contact_opportunities(contact_id)
            """)
            # ── Email conversation thread store (inbound + outbound) ──
            await db.execute("""
                CREATE TABLE IF NOT EXISTS email_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    sent_email_id INTEGER,
                    contact_id INTEGER,
                    direction TEXT NOT NULL,           -- 'inbound' | 'outbound'
                    from_address TEXT DEFAULT '',
                    from_name TEXT DEFAULT '',
                    to_address TEXT DEFAULT '',
                    subject TEXT DEFAULT '',
                    body_text TEXT DEFAULT '',
                    graph_message_id TEXT DEFAULT '',
                    is_auto_reply INTEGER DEFAULT 0,
                    intent_category TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_email_messages_conv
                ON email_messages(conversation_id)
            """)
            # ── Human-in-the-loop reply review queue ──
            await db.execute("""
                CREATE TABLE IF NOT EXISTS reply_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    sent_email_id INTEGER,
                    contact_id INTEGER,
                    trigger_message_id INTEGER,
                    intent_category TEXT DEFAULT 'general',
                    requires_human INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'pending_review',  -- pending_review | sent | dismissed | auto_sent
                    recipient_email TEXT DEFAULT '',
                    recipient_name TEXT DEFAULT '',
                    draft_subject TEXT DEFAULT '',
                    draft_body TEXT DEFAULT '',
                    attachment_path TEXT DEFAULT '',
                    attachment_name TEXT DEFAULT '',
                    client_message TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now')),
                    sent_at TEXT DEFAULT NULL
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_reply_drafts_status
                ON reply_drafts(status)
            """)
            # ── UI notifications ──
            await db.execute("""
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    type TEXT NOT NULL,                -- review_needed | auto_sent | client_reply
                    title TEXT DEFAULT '',
                    message TEXT DEFAULT '',
                    conversation_id TEXT DEFAULT '',
                    draft_id INTEGER,
                    contact_id INTEGER,
                    is_read INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_notifications_read
                ON notifications(is_read)
            """)
            await db.commit()

        # Create default admin if no users exist
        await self._ensure_default_admin()
        await self._seed_opportunities()
        await self._seed_dummy_contacts()
        logger.info("Database initialized successfully")

    async def save_transcription(self, result: TranscriptionResult) -> int:
        """Save transcription result to SQLite and JSON."""
        async with aiosqlite.connect(self.db_path) as db:
            # Add new NLP columns if they don't exist yet (migration safety)
            for col, col_type in [
                ("refined_text",       "TEXT"),
                ("summary",            "TEXT"),
                ("sentiment",          "TEXT"),
                ("sentiment_score",    "REAL"),
                ("flagged_for_review", "INTEGER"),
                ("speaker_transcript", "TEXT"),
                ("lead_stage",         "TEXT"),
                ("sales_intent",       "TEXT"),
                ("sales_objections",   "TEXT"),
                ("next_action",        "TEXT"),
                ("stage_reason",       "TEXT"),
                ("customer_company",   "TEXT"),
                ("receiver_name",      "TEXT"),
                ("caller_name",        "TEXT"),
                ("customer_pain_points", "TEXT"),
            ]:
                try:
                    await db.execute(
                        f"ALTER TABLE transcriptions ADD COLUMN {col} {col_type} DEFAULT NULL"
                    )
                    await db.commit()
                except Exception:
                    pass  # Column already exists

            cursor = await db.execute(
                """INSERT INTO transcriptions
                   (filename, language, duration, full_text, avg_confidence,
                    processing_time, model_used, status,
                    refined_text, summary, sentiment, sentiment_score,
                    flagged_for_review, speaker_transcript,
                    lead_stage, sales_intent, sales_objections, next_action, stage_reason,
                    customer_company, receiver_name, caller_name, customer_pain_points)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    result.filename, result.language, result.duration,
                    result.full_text, result.avg_confidence,
                    result.processing_time, result.model_used, result.status,
                    result.refined_text,
                    result.summary,
                    result.sentiment,
                    result.sentiment_score,
                    int(result.flagged_for_review),
                    json.dumps(
                        [s.model_dump() for s in result.speaker_transcript]
                        if result.speaker_transcript else []
                    ),
                    result.lead_stage,
                    result.sales_intent,
                    result.sales_objections,
                    result.next_action,
                    result.stage_reason,
                    result.customer_company,
                    result.receiver_name,
                    result.caller_name,
                    result.customer_pain_points,
                )
            )
            transcription_id = cursor.lastrowid

            for seg in result.segments:
                await db.execute(
                    """INSERT INTO segments
                       (transcription_id, segment_index, start_time, end_time,
                        text, confidence, words_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        transcription_id, seg.id, seg.start, seg.end,
                        seg.text, seg.confidence,
                        json.dumps(seg.words or [])
                    )
                )
            await db.commit()

        # Also save as JSON
        await self._save_json(transcription_id, result)

        logger.info(f"Saved transcription #{transcription_id}: {result.filename}")
        return transcription_id

    async def _save_json(self, transcription_id: int, result: TranscriptionResult):
        """Export transcription to a JSON file."""
        json_data = {
            "id":               transcription_id,
            "filename":         result.filename,
            "language":         result.language,
            "duration":         result.duration,
            "full_text":        result.full_text,
            "refined_text":     result.refined_text,
            "summary":          result.summary,
            "sentiment":        result.sentiment,
            "sentiment_score":  result.sentiment_score,
            "flagged_for_review": result.flagged_for_review,
            "speaker_transcript": [
                s.model_dump() for s in result.speaker_transcript
            ] if result.speaker_transcript else [],
            # ── Sales Intelligence ──
            "lead_stage":       result.lead_stage,
            "sales_intent":     result.sales_intent,
            "sales_objections": json.loads(result.sales_objections or "[]"),
            "next_action":      result.next_action,
            "stage_reason":     result.stage_reason,
            # ── CRM ──
            "customer_company":    result.customer_company,
            "receiver_name":       result.receiver_name,
            "caller_name":         result.caller_name,
            "customer_pain_points": json.loads(result.customer_pain_points or "[]"),
            # ── Metadata ──
            "avg_confidence":   result.avg_confidence,
            "created_at":       result.created_at.isoformat(),
            "processing_time":  result.processing_time,
            "model_used":       result.model_used,
            "status":           result.status,
            "segments": [
                {
                    "id":         s.id,
                    "start":      s.start,
                    "end":        s.end,
                    "text":       s.text,
                    "confidence": s.confidence,
                    "words":      s.words or []
                }
                for s in result.segments
            ]
        }

        json_path = self.export_path / f"transcription_{transcription_id}.json"
        json_path.write_text(json.dumps(json_data, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info(f"JSON exported: {json_path}")


    async def get_transcription(self, transcription_id: int) -> Optional[dict]:
        """Retrieve a transcription by ID."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM transcriptions WHERE id = ?",
                (transcription_id,)
            )
            row = await cursor.fetchone()
            if not row:
                return None

            t = dict(row)

            # These fields are stored as JSON strings in SQLite — parse them so
            # the API always returns proper arrays, never raw strings.
            for field in ("speaker_transcript", "sales_objections", "customer_pain_points"):
                raw = t.get(field)
                if isinstance(raw, str):
                    try:
                        t[field] = json.loads(raw)
                    except Exception:
                        t[field] = []
                elif raw is None:
                    t[field] = []

            cursor = await db.execute(
                "SELECT * FROM segments WHERE transcription_id = ? ORDER BY segment_index",
                (transcription_id,)
            )
            segments = [dict(r) for r in await cursor.fetchall()]
            t["segments"] = segments
            return t

    async def list_transcriptions(self) -> List[TranscriptionListItem]:
        """List all transcriptions."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT id, filename, duration, language, avg_confidence, created_at, status, "
                "sentiment, sentiment_score, flagged_for_review, summary, speaker_transcript, "
                "lead_stage, sales_intent, customer_company, receiver_name, caller_name "
                "FROM transcriptions ORDER BY created_at DESC"
            )
            rows = await cursor.fetchall()
            result_list = []
            for r in rows:
                raw_sp = r["speaker_transcript"]
                sp_list = json.loads(raw_sp) if raw_sp else []
                speaker_count = len({s["speaker"] for s in sp_list}) if sp_list else None
                result_list.append(
                    TranscriptionListItem(
                        id=r["id"],
                        filename=r["filename"],
                        duration=r["duration"],
                        language=r["language"],
                        avg_confidence=r["avg_confidence"],
                        created_at=r["created_at"],
                        status=r["status"],
                        sentiment=r["sentiment"],
                        sentiment_score=r["sentiment_score"],
                        flagged_for_review=bool(r["flagged_for_review"]),
                        summary=r["summary"],
                        speaker_count=speaker_count,
                        lead_stage=r["lead_stage"],
                        sales_intent=r["sales_intent"],
                        customer_company=_normalize_company(r["customer_company"]),
                        receiver_name=r["receiver_name"],
                        caller_name=r["caller_name"],
                    )
                )
            return result_list

    async def delete_transcription(self, transcription_id: int) -> bool:
        """Delete a transcription and its segments."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM segments WHERE transcription_id = ?",
                (transcription_id,)
            )
            cursor = await db.execute(
                "DELETE FROM transcriptions WHERE id = ?",
                (transcription_id,)
            )
            await db.commit()
            deleted = cursor.rowcount > 0

        # Also remove JSON
        json_path = self.export_path / f"transcription_{transcription_id}.json"
        if json_path.exists():
            json_path.unlink()

        return deleted

    async def save_pipeline_log(self, job_id: str, agent_name: str,
                                 status: str, message: str,
                                 retry_count: int = 0, details: dict = None):
        """Save a pipeline agent log entry."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO pipeline_logs
                   (job_id, agent_name, status, message, retry_count, details_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (job_id, agent_name, status, message, retry_count,
                 json.dumps(details or {}))
            )
            await db.commit()

    async def get_analytics(self) -> dict:
        """Aggregate sales intelligence data for the Analytics Dashboard."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            # ── Total calls ──
            cur = await db.execute("SELECT COUNT(*) as total FROM transcriptions")
            row = await cur.fetchone()
            total_calls = row["total"] if row else 0

            # ── Stage distribution ──
            cur = await db.execute(
                "SELECT lead_stage, COUNT(*) as cnt FROM transcriptions "
                "WHERE lead_stage IS NOT NULL GROUP BY lead_stage"
            )
            by_stage = {r["lead_stage"]: r["cnt"] for r in await cur.fetchall()}

            # ── Sentiment distribution ──
            cur = await db.execute(
                "SELECT sentiment, COUNT(*) as cnt FROM transcriptions "
                "WHERE sentiment IS NOT NULL GROUP BY sentiment"
            )
            by_sentiment = {r["sentiment"]: r["cnt"] for r in await cur.fetchall()}

            # ── Intent distribution ──
            cur = await db.execute(
                "SELECT sales_intent, COUNT(*) as cnt FROM transcriptions "
                "WHERE sales_intent IS NOT NULL GROUP BY sales_intent"
            )
            by_intent = {r["sales_intent"]: r["cnt"] for r in await cur.fetchall()}

            # ── Win rate ──
            won  = by_stage.get("T4 Won",  0)
            lost = by_stage.get("T4 Loss", 0)
            win_rate = round(won / (won + lost) * 100, 1) if (won + lost) > 0 else None

            # ── Average duration ──
            cur = await db.execute(
                "SELECT AVG(duration) as avg_dur FROM transcriptions WHERE duration > 0"
            )
            row = await cur.fetchone()
            avg_duration = round(row["avg_dur"] or 0, 1)

            # ── Calls this week ──
            cur = await db.execute(
                "SELECT COUNT(*) as cnt FROM transcriptions "
                "WHERE created_at >= datetime('now', '-7 days')"
            )
            row = await cur.fetchone()
            calls_this_week = row["cnt"] if row else 0

            # ── Top objections ──
            cur = await db.execute(
                "SELECT sales_objections FROM transcriptions "
                "WHERE sales_objections IS NOT NULL AND sales_objections != '[]'"
            )
            obj_counts: dict = {}
            for row in await cur.fetchall():
                try:
                    for obj in json.loads(row["sales_objections"]):
                        obj = obj.strip()
                        if obj:
                            obj_counts[obj] = obj_counts.get(obj, 0) + 1
                except Exception:
                    pass
            top_objections = sorted(obj_counts.items(), key=lambda x: -x[1])[:6]

            return {
                "total_calls":     total_calls,
                "calls_this_week": calls_this_week,
                "avg_duration":    avg_duration,
                "win_rate":        win_rate,
                "by_stage":        by_stage,
                "by_sentiment":    by_sentiment,
                "by_intent":       by_intent,
                "top_objections":  [[k, v] for k, v in top_objections],
            }


    async def get_followups(self) -> list:
        """Get all calls for the Follow-up & Email tab. Items needing follow-up are flagged."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT id, filename, created_at, lead_stage, sales_intent, "
                "next_action, customer_company, receiver_name, caller_name, summary, "
                "customer_pain_points, sales_objections "
                "FROM transcriptions "
                "ORDER BY created_at DESC"
            )
            rows = await cursor.fetchall()
            items = []
            for r in rows:
                pain_raw = r["customer_pain_points"] or "[]"
                try:
                    pains = json.loads(pain_raw)
                except Exception:
                    pains = []
                obj_raw = r["sales_objections"] or "[]"
                try:
                    objs = json.loads(obj_raw)
                except Exception:
                    objs = []

                stage = r["lead_stage"] or "Suspect"
                next_act = r["next_action"] or ""
                # A call needs follow-up if it has a next_action and is not won/lost
                needs_followup = bool(
                    next_act.strip()
                    and stage not in ("T4 Won", "T4 Loss")
                )

                items.append({
                    "id":                r["id"],
                    "filename":          r["filename"],
                    "created_at":        r["created_at"],
                    "lead_stage":        stage,
                    "sales_intent":      r["sales_intent"] or "Medium",
                    "next_action":       next_act,
                    "customer_company":  _normalize_company(r["customer_company"]),
                    "receiver_name":     r["receiver_name"] or "",
                    "caller_name":       r["caller_name"] or "",
                    "summary":           r["summary"] or "",
                    "pain_points":       pains,
                    "objections":        objs,
                    "needs_followup":    needs_followup,
                })
            # Sort: follow-up needed first, then general
            items.sort(key=lambda x: (0 if x["needs_followup"] else 1))
            return items


    async def _ensure_default_admin(self):
        """Create the default admin account on first startup if no users exist."""
        from config.settings import settings
        from app.core.auth import hash_password
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT COUNT(*) FROM users")
            row = await cur.fetchone()
            if row and row[0] == 0:
                await db.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (settings.default_admin_name,
                     settings.default_admin_email,
                     hash_password(settings.default_admin_password),
                     "admin"),
                )
                await db.commit()
                logger.info(
                    f"Default admin created: {settings.default_admin_email} "
                    f"/ password: {settings.default_admin_password}"
                )

    # ── User CRUD ──────────────────────────────────────────────────────────────

    async def create_user(self, name: str, email: str, password_hash: str, role: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            try:
                cur = await db.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, email, password_hash, role),
                )
                await db.commit()
                return cur.lastrowid
            except Exception:
                raise ValueError(f"Email already exists: {email}")

    async def get_user_by_email(self, email: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM users WHERE email = ?", (email.lower().strip(),)
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_user_by_id(self, user_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def list_users(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT id, name, email, role, created_at FROM users ORDER BY created_at DESC"
            )
            return [dict(r) for r in await cur.fetchall()]

    # ── Pipeline (Kanban) ──────────────────────────────────────────────────────

    async def get_pipeline_by_stage(self) -> dict:
        """Return transcriptions grouped by lead_stage for the Kanban board."""
        stages = ["Suspect", "T0", "T1", "T2", "T3", "T4 Won", "T4 Loss"]
        result = {s: [] for s in stages}
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """SELECT id, customer_company, receiver_name, caller_name,
                          lead_stage, sales_intent, created_at, next_action
                   FROM transcriptions
                   WHERE lead_stage IS NOT NULL
                   ORDER BY created_at DESC"""
            )
            for row in await cur.fetchall():
                r = dict(row)
                stage = r.get("lead_stage", "T0")
                if stage in result:
                    result[stage].append({
                        "id":               r["id"],
                        "customer_company": _normalize_company(r["customer_company"]),
                        "receiver_name":    r["receiver_name"] or "",
                        "caller_name":      r["caller_name"] or "",
                        "lead_stage":       stage,
                        "sales_intent":     r["sales_intent"] or "Medium",
                        "created_at":       r["created_at"] or "",
                        "next_action":      r["next_action"] or "",
                    })
        return result

    async def update_lead_stage(self, transcription_id: int, new_stage: str) -> bool:
        """Update the lead_stage of a transcription (Kanban drag-and-drop)."""
        valid = {"Suspect", "T0", "T1", "T2", "T3", "T4 Won", "T4 Loss"}
        if new_stage not in valid:
            return False
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE transcriptions SET lead_stage = ? WHERE id = ?",
                (new_stage, transcription_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def save_sent_email(
        self,
        recipient_email: str,
        subject: str,
        conversation_id: str = "",
        graph_message_id: str = "",
        recipient_name: str = "",
        transcription_id: int = None,
        context: dict = None,
    ) -> int:
        """Track a sent email for auto-reply monitoring."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO sent_emails
                   (recipient_email, recipient_name, subject, conversation_id,
                    graph_message_id, transcription_id, context_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    recipient_email,
                    recipient_name or "",
                    subject or "",
                    conversation_id or "",
                    graph_message_id or "",
                    transcription_id,
                    json.dumps(context or {}),
                )
            )
            await db.commit()
            sent_id = cursor.lastrowid
        conv_preview = (conversation_id or "")[:20]
        logger.info(f"Tracked sent email #{sent_id} to {recipient_email} (conv: {conv_preview}…)")
        return sent_id

    async def find_sent_email_by_conversation(self, conversation_id: str) -> Optional[dict]:
        """Find a tracked sent email by conversation ID."""
        if not conversation_id:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM sent_emails WHERE conversation_id = ? ORDER BY sent_at DESC LIMIT 1",
                (conversation_id,)
            )
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def mark_auto_reply_sent(self, sent_email_id: int, replied_from: str = ""):
        """Mark that an auto-reply has been sent for this tracked email."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """UPDATE sent_emails
                   SET auto_reply_sent = 1, auto_reply_at = datetime('now'), replied_from = ?
                   WHERE id = ?""",
                (replied_from, sent_email_id)
            )
            await db.commit()

    async def get_sent_emails(self) -> list:
        """Get all tracked sent emails (newest first) for the dashboard."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                "SELECT * FROM sent_emails ORDER BY sent_at DESC LIMIT 100"
            )
            return [dict(r) for r in await cursor.fetchall()]


    # ── Opportunities Seed + CRUD ──────────────────────────────────────────────

    async def _seed_opportunities(self):
        """Insert BCI's opportunity catalog on first run (idempotent)."""
        catalog = [
            ("Artificial Intelligence", "AI and automation solutions for enterprise", "Sona Banerjee", "#8B5CF6"),
            ("Humanet", "HR and payroll management system", "Sona Banerjee", "#EC4899"),
            ("LN", "Infor LN ERP for manufacturing and distribution", "Mutturaj", "#F59E0B"),
            ("Microsoft", "Microsoft 365, Dynamics and Azure solutions", "Ashok Kumar", "#0EA5E9"),
            ("Syteline", "Infor SyteLine ERP for discrete manufacturing", "Rajib Deka", "#10B981"),
            ("Dedicated", "Dedicated support and managed services", "Rajib Deka", "#6B7280"),
        ]
        async with aiosqlite.connect(self.db_path) as db:
            for name, desc, rep, color in catalog:
                await db.execute(
                    """INSERT OR IGNORE INTO opportunities (name, description, assigned_rep, color)
                       VALUES (?, ?, ?, ?)""",
                    (name, desc, rep, color),
                )
            await db.commit()

    async def _seed_dummy_contacts(self):
        """Seed realistic dummy contacts for demo purposes (idempotent)."""
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT COUNT(*) FROM contacts")
            row = await cur.fetchone()
            if row and row[0] >= 25:
                return  # Already seeded with dummy data


        # -- Dummy contact data --
        # Format: (phone, company, contact_name, email, customer_type, assigned_rep, notes, opportunity_names)
        dummy_contacts = [
            # ── Existing Clients (actively using BCI products) ──
            ("9876543210", "Tata Steel Limited",           "Ramesh Iyer",       "ramesh.iyer@tatasteel.com",      "existing", "Rajib Deka",    "Key account — Jamshedpur plant",          ["Syteline", "Dedicated"]),
            ("9845123456", "Mahindra & Mahindra",          "Priya Sharma",      "priya.sharma@mahindra.com",      "existing", "Mutturaj",      "Auto division ERP rollout in progress",   ["LN", "Microsoft"]),
            ("9123456789", "Larsen & Toubro",              "Suresh Nair",       "suresh.nair@lntecc.com",         "existing", "Ashok Kumar",   "Infra division, 3-year contract",         ["Microsoft", "Dedicated"]),
            ("9988776655", "Bharat Forge Limited",         "Anita Kulkarni",    "anita.k@bharatforge.com",        "existing", "Rajib Deka",    "Forging division — Pune HQ",              ["LN"]),
            ("9765432100", "Godrej Industries",            "Kavita Menon",      "kavita.menon@godrej.com",        "existing", "Sona Banerjee", "Implemented Humanet for 2000+ employees", ["Humanet", "Artificial Intelligence"]),
            ("9823456780", "Wipro Infrastructure",        "Arun Pandey",       "arun.pandey@wipro.com",          "existing", "Sona Banerjee", "AI pilot project signed",                 ["Artificial Intelligence", "Microsoft"]),
            ("9654321098", "Bosch India",                  "Vikram Rao",        "vikram.rao@bosch.in",            "existing", "Mutturaj",      "Manufacturing ERP — Bengaluru",           ["LN", "Syteline"]),
            ("9711223344", "Ashok Leyland",                "Deepa Krishnan",    "deepa.k@ashokleyland.com",       "existing", "Rajib Deka",    "Truck manufacturing, SyteLine go-live done", ["Syteline"]),
            ("9900112233", "Havells India",                "Mohit Gupta",       "mohit.gupta@havells.com",        "existing", "Ashok Kumar",   "MS Dynamics 365 live",                    ["Microsoft", "Humanet"]),
            ("9456789012", "JSW Steel",                    "Rohit Verma",       "rohit.verma@jsw.in",             "existing", "Mutturaj",      "LN ERP — Toranagallu plant",              ["LN", "Dedicated"]),
            ("9312345678", "Tata Motors",                  "Sneha Patil",       "sneha.patil@tatamotors.com",     "existing", "Sona Banerjee", "AI & analytics expansion in discussion",  ["Artificial Intelligence", "Syteline"]),
            ("9234567890", "Apollo Hospitals",             "Dr. Rajan Mehta",   "rajan.mehta@apollohospitals.com","existing", "Ashok Kumar",   "HR module running, payroll next",         ["Humanet"]),

            # ── New Leads (never bought from BCI) ──
            ("9567891234", "Reliance Industries",          "Amit Shah",         "amit.shah@ril.com",              "new",      "Sona Banerjee", "Prospecting — retail & energy division",  []),
            ("9678901234", "Infosys BPM",                  "Lalita Krishnaswamy","lalita.k@infosys.com",          "new",      "Ashok Kumar",   "ERP modernization RFQ received",          []),
            ("9789012345", "Sun Pharmaceutical",           "Dr. Nikhil Joshi",  "nikhil.joshi@sunpharma.com",    "new",      "Rajib Deka",    "Manufacturing compliance need",           []),
            ("9890123456", "ITC Limited",                  "Meenakshi Rao",     "meenakshi.rao@itc.in",          "new",      "Mutturaj",      "FMCG supply chain pain points",           []),
            ("9001234567", "Bajaj Auto",                   "Sunil Kulkarni",    "sunil.k@bajajauto.com",          "new",      "Rajib Deka",    "Looking at Syteline for Pune plant",      []),
            ("9112345678", "Hindustan Unilever",           "Poonam Desai",      "poonam.desai@hul.com",           "new",      "Sona Banerjee", "HR transformation project — 10K employees",[]),
            ("9223344556", "Hero MotoCorp",                "Rajendra Singh",    "rajendra.singh@heromotocorp.com","new",      "Ashok Kumar",   "Legacy ERP replacement study",            []),
            ("9334455667", "Dabur India",                  "Nandita Ghosh",     "nandita.ghosh@dabur.com",        "new",      "Mutturaj",      "Supply chain ERP interest",               []),
            ("9445566778", "Marico Limited",               "Farhan Qureshi",    "farhan.q@marico.com",            "new",      "Sona Banerjee", "AI chatbot for field sales",              []),
            ("9556677889", "Pidilite Industries",          "Geeta Nambiar",     "geeta.n@pidilite.com",           "new",      "Rajib Deka",    "Adhesives manufacturing ERP",             []),
            ("9667788990", "Thermax Limited",              "Sanjay Bhatt",      "sanjay.bhatt@thermax.com",       "new",      "Ashok Kumar",   "Energy solutions — Pune",                 []),
            ("9778899001", "Kirloskar Brothers",           "Pooja Iyer",        "pooja.iyer@kirloskar.com",       "new",      "Mutturaj",      "Pump manufacturing automation",           []),
            ("9889900112", "Crompton Greaves Consumer",   "Tarun Malhotra",    "tarun.m@crompton.co.in",         "new",      "Ashok Kumar",   "Consumer electronics ERP inquiry",        []),
        ]

        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            for phone, company, name, email, ctype, rep, notes, opp_names in dummy_contacts:
                # Upsert contact
                cur = await db.execute(
                    "SELECT id FROM contacts WHERE phone_number = ?", (phone,)
                )
                existing_row = await cur.fetchone()
                if existing_row:
                    contact_id = existing_row["id"]
                else:
                    cur = await db.execute(
                        """INSERT INTO contacts
                           (phone_number, company_name, contact_name, email,
                            customer_type, assigned_rep, notes, total_calls,
                            first_call_date, last_call_date)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now','-'||abs(random()%180)||' days'),
                                   datetime('now','-'||abs(random()%30)||' days'))""",
                        (phone, company, name, email, ctype, rep, notes,
                         (5 if ctype == 'existing' else 1)),
                    )
                    contact_id = cur.lastrowid

                # Link opportunities
                for opp_name in opp_names:
                    opp_cur = await db.execute(
                        "SELECT id FROM opportunities WHERE name = ?", (opp_name,)
                    )
                    opp_row = await opp_cur.fetchone()
                    if opp_row:
                        await db.execute(
                            """INSERT OR IGNORE INTO contact_opportunities
                               (contact_id, opportunity_id, status)
                               VALUES (?, ?, 'active')""",
                            (contact_id, opp_row["id"])
                        )

            await db.commit()
        logger.info("Dummy contacts seeded successfully")

    async def list_opportunities(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM opportunities ORDER BY name"
            )
            return [dict(r) for r in await cur.fetchall()]

    async def get_opportunity_by_name(self, name: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM opportunities WHERE name = ?", (name,)
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    # ── Contacts CRUD ──────────────────────────────────────────────────────────

    async def upsert_contact(
        self,
        phone_number: str,
        company_name: str = "",
        contact_name: str = "",
        email: str = "",
        customer_type: str = "new",
        assigned_rep: str = "",
        notes: str = "",
    ) -> int:
        """Create or update a contact. Returns contact_id."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT id FROM contacts WHERE phone_number = ?", (phone_number,)
            )
            existing = await cur.fetchone()
            if existing:
                await db.execute(
                    """UPDATE contacts SET
                       company_name = COALESCE(NULLIF(?, ''), company_name),
                       contact_name = COALESCE(NULLIF(?, ''), contact_name),
                       email        = COALESCE(NULLIF(?, ''), email),
                       assigned_rep = COALESCE(NULLIF(?, ''), assigned_rep),
                       notes        = COALESCE(NULLIF(?, ''), notes)
                       WHERE phone_number = ?""",
                    (company_name, contact_name, email, assigned_rep, notes, phone_number),
                )
                await db.commit()
                return existing["id"]
            else:
                cur = await db.execute(
                    """INSERT INTO contacts
                       (phone_number, company_name, contact_name, email,
                        customer_type, assigned_rep, notes, first_call_date, last_call_date)
                       VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))""",
                    (phone_number, company_name, contact_name, email,
                     customer_type, assigned_rep, notes),
                )
                await db.commit()
                return cur.lastrowid

    async def get_contact_by_phone(self, phone_number: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM contacts WHERE phone_number = ?", (phone_number,)
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_contact_by_company(self, company_name: str) -> Optional[dict]:
        """Fuzzy-match a contact by company name (case-insensitive LIKE)."""
        if not company_name:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM contacts WHERE LOWER(company_name) LIKE LOWER(?) LIMIT 1",
                (f"%{company_name.strip()}%",)
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_upsell_suggestion(self, contact_id: int) -> Optional[str]:
        """Return the first opportunity the contact does NOT currently have."""
        all_opps = ["Artificial Intelligence", "Humanet", "LN", "Microsoft", "Syteline", "Dedicated"]
        detail   = await self.get_contact_detail(contact_id)
        existing = {o["name"] for o in (detail.get("opportunities") or [])}
        missing  = [o for o in all_opps if o not in existing]
        if not missing:
            return None
        cross_sell = {
            "Syteline": "Artificial Intelligence",
            "LN": "Artificial Intelligence",
            "Microsoft": "Humanet",
            "Humanet": "Microsoft",
            "Artificial Intelligence": "Syteline",
            "Dedicated": "Syteline",
        }
        for owned in existing:
            sugg = cross_sell.get(owned)
            if sugg and sugg in missing:
                return sugg
        return missing[0]

    async def import_contacts_bulk(self, rows: list) -> dict:
        """
        Bulk-import contacts from parsed Excel/CSV data.
        Each row: {phone_number, company_name, contact_name, email,
                   customer_type, assigned_rep, opportunity_name}
        Returns {imported, updated, errors}.
        """
        imported = updated = errors = 0
        for row in rows:
            try:
                phone = (row.get("phone_number") or "").strip()
                if not phone:
                    errors += 1
                    continue
                cid = await self.upsert_contact(
                    phone_number  = phone,
                    company_name  = row.get("company_name", ""),
                    contact_name  = row.get("contact_name", ""),
                    email         = row.get("email", ""),
                    customer_type = row.get("customer_type", "new"),
                    assigned_rep  = row.get("assigned_rep", ""),
                    notes         = row.get("notes", ""),
                )
                # Link to opportunity if provided
                opp_name = (row.get("opportunity_name") or "").strip()
                if opp_name and cid:
                    async with aiosqlite.connect(self.db_path) as db:
                        db.row_factory = aiosqlite.Row
                        cur = await db.execute(
                            "SELECT id FROM opportunities WHERE LOWER(name) = LOWER(?)",
                            (opp_name,)
                        )
                        opp_row = await cur.fetchone()
                        if opp_row:
                            await self.link_contact_opportunity(
                                contact_id=cid,
                                opportunity_id=opp_row["id"],
                                status="active",
                            )
                imported += 1
            except Exception as e:
                logger.warning(f"Import row error: {e}")
                errors += 1
        return {"imported": imported, "updated": updated, "errors": errors}

    async def get_contact_by_id(self, contact_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM contacts WHERE id = ?", (contact_id,)
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def update_contact_call(
        self,
        phone_number: str,
        company_name: str = "",
        contact_name: str = "",
        caller_name: str = "",
    ):
        """Increment call count, update last_call_date, and fill in missing details."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """UPDATE contacts SET
                   total_calls  = total_calls + 1,
                   last_call_date = datetime('now'),
                   customer_type  = 'existing',
                   company_name   = COALESCE(NULLIF(?, ''), company_name),
                   contact_name   = COALESCE(NULLIF(?, ''), contact_name),
                   assigned_rep   = COALESCE(NULLIF(?, ''), assigned_rep)
                   WHERE phone_number = ?""",
                (company_name, contact_name, caller_name, phone_number),
            )
            await db.commit()

    async def list_contacts(
        self,
        customer_type: Optional[str] = None,
        assigned_rep: Optional[str] = None,
        opportunity_name: Optional[str] = None,
    ) -> list:
        """List contacts with their linked opportunity names, with optional filters."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            query = """
                SELECT c.*,
                       GROUP_CONCAT(o.name, ', ') AS opportunity_names,
                       GROUP_CONCAT(co.status, ', ') AS opportunity_statuses,
                       GROUP_CONCAT(o.color, ', ') AS opportunity_colors
                FROM contacts c
                LEFT JOIN contact_opportunities co ON co.contact_id = c.id
                LEFT JOIN opportunities o ON o.id = co.opportunity_id
            """
            where, params = [], []
            if customer_type:
                where.append("c.customer_type = ?")
                params.append(customer_type)
            if assigned_rep:
                where.append("c.assigned_rep = ?")
                params.append(assigned_rep)
            if where:
                query += " WHERE " + " AND ".join(where)
            query += " GROUP BY c.id ORDER BY c.last_call_date DESC"
            cur = await db.execute(query, params)
            rows = [dict(r) for r in await cur.fetchall()]

        # Filter by opportunity name post-query (GROUP_CONCAT already happened)
        if opportunity_name:
            rows = [r for r in rows if opportunity_name in (r.get("opportunity_names") or "")]
        return rows

    async def get_contact_detail(self, contact_id: int) -> dict:
        """Return contact + linked opportunities + call history (transcriptions)."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row

            cur = await db.execute(
                "SELECT * FROM contacts WHERE id = ?", (contact_id,)
            )
            contact = await cur.fetchone()
            if not contact:
                return {}
            contact = dict(contact)

            # Linked opportunities with details
            cur = await db.execute(
                """SELECT co.id, co.status, co.notes, co.created_at,
                          o.id AS opp_id, o.name, o.description, o.assigned_rep, o.color
                   FROM contact_opportunities co
                   JOIN opportunities o ON o.id = co.opportunity_id
                   WHERE co.contact_id = ?
                   ORDER BY co.created_at DESC""",
                (contact_id,),
            )
            contact["opportunities"] = [dict(r) for r in await cur.fetchall()]

            # Call history (transcriptions linked to this contact)
            # contact_id column is added lazily; guard against it not existing yet
            try:
                cur = await db.execute(
                    """SELECT id, filename, created_at, lead_stage, summary,
                              customer_company, receiver_name, caller_name, sales_intent
                       FROM transcriptions
                       WHERE contact_id = ?
                       ORDER BY created_at DESC LIMIT 20""",
                    (contact_id,),
                )
                contact["call_history"] = [dict(r) for r in await cur.fetchall()]
            except Exception:
                contact["call_history"] = []

        return contact

    async def link_contact_opportunity(
        self,
        contact_id: int,
        opportunity_id: int,
        status: str = "prospect",
        notes: str = "",
    ) -> int:
        """Link an opportunity to a contact (INSERT OR IGNORE)."""
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """INSERT OR IGNORE INTO contact_opportunities
                   (contact_id, opportunity_id, status, notes)
                   VALUES (?, ?, ?, ?)""",
                (contact_id, opportunity_id, status, notes),
            )
            await db.commit()
            return cur.lastrowid or 0

    async def update_contact_opportunity_status(
        self, contact_id: int, opportunity_id: int, status: str
    ) -> bool:
        valid = {"prospect", "active", "pitched", "closed_won", "closed_lost"}
        if status not in valid:
            return False
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """UPDATE contact_opportunities SET status = ?
                   WHERE contact_id = ? AND opportunity_id = ?""",
                (status, contact_id, opportunity_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def link_transcription_to_contact(
        self, transcription_id: int, contact_id: int
    ):
        """Set contact_id on a transcription record (migration-safe ALTER TABLE)."""
        async with aiosqlite.connect(self.db_path) as db:
            try:
                await db.execute(
                    "ALTER TABLE transcriptions ADD COLUMN contact_id INTEGER DEFAULT NULL"
                )
                await db.commit()
            except Exception:
                pass  # Column already exists
            await db.execute(
                "UPDATE transcriptions SET contact_id = ? WHERE id = ?",
                (contact_id, transcription_id),
            )
            await db.commit()

    async def get_contacts_summary(self) -> dict:
        """Return counts for the contacts dashboard header."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT customer_type, COUNT(*) as cnt FROM contacts GROUP BY customer_type"
            )
            by_type = {r["customer_type"]: r["cnt"] for r in await cur.fetchall()}
            cur = await db.execute("SELECT COUNT(*) as total FROM contacts")
            row = await cur.fetchone()
            return {
                "total": row["total"] if row else 0,
                "new": by_type.get("new", 0),
                "existing": by_type.get("existing", 0),
            }


    # ── Email Conversation Thread ──────────────────────────────────────────────

    async def save_email_message(
        self,
        conversation_id: str,
        direction: str,
        from_address: str = "",
        from_name: str = "",
        to_address: str = "",
        subject: str = "",
        body_text: str = "",
        graph_message_id: str = "",
        sent_email_id: int = None,
        contact_id: int = None,
        is_auto_reply: int = 0,
        intent_category: str = "",
    ) -> int:
        """Store one inbound or outbound message in a conversation thread."""
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """INSERT INTO email_messages
                   (conversation_id, sent_email_id, contact_id, direction,
                    from_address, from_name, to_address, subject, body_text,
                    graph_message_id, is_auto_reply, intent_category)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (conversation_id, sent_email_id, contact_id, direction,
                 from_address, from_name, to_address, subject, body_text,
                 graph_message_id, is_auto_reply, intent_category),
            )
            await db.commit()
            return cur.lastrowid

    async def list_conversations(self) -> list:
        """Return one summary row per conversation_id, most recently active first."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("""
                SELECT
                    em.conversation_id,
                    MAX(em.created_at)  AS last_activity,
                    COUNT(*)            AS total_messages,
                    SUM(CASE WHEN em.direction = 'inbound'  THEN 1 ELSE 0 END) AS inbound_count,
                    SUM(CASE WHEN em.direction = 'outbound' THEN 1 ELSE 0 END) AS outbound_count,
                    (SELECT subject      FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_subject,
                    (SELECT body_text    FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_body,
                    (SELECT direction    FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_direction,
                    (SELECT from_name    FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_from_name,
                    (SELECT from_address FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_from_address,
                    (SELECT intent_category FROM email_messages WHERE conversation_id = em.conversation_id ORDER BY created_at DESC LIMIT 1) AS last_intent,
                    COALESCE(c.contact_name,  '') AS contact_name,
                    COALESCE(c.company_name,  '') AS contact_company,
                    COALESCE(c.phone_number,  '') AS contact_phone,
                    COALESCE(se.recipient_email, '') AS recipient_email,
                    COALESCE(se.recipient_name,  '') AS recipient_name
                FROM email_messages em
                LEFT JOIN contacts    c  ON em.contact_id    = c.id
                LEFT JOIN sent_emails se ON em.sent_email_id = se.id
                GROUP BY em.conversation_id
                ORDER BY last_activity DESC
            """)
            return [dict(r) for r in await cur.fetchall()]

    async def get_email_message_by_graph_id(self, graph_message_id: str) -> Optional[dict]:
        """Dedupe helper — has this inbound Graph message already been stored?"""
        if not graph_message_id:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM email_messages WHERE graph_message_id = ? LIMIT 1",
                (graph_message_id,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_conversation_messages(self, conversation_id: str) -> list:
        """Return all messages in a thread, oldest first."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM email_messages WHERE conversation_id = ? ORDER BY created_at ASC",
                (conversation_id,),
            )
            return [dict(r) for r in await cur.fetchall()]

    async def get_thread_history_for_prompt(self, conversation_id: str, limit: int = 3) -> str:
        """Return the last N messages as a readable transcript for LLM context."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT direction, from_name, from_address, body_text, created_at "
                "FROM email_messages WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?",
                (conversation_id, limit),
            )
            rows = [dict(r) for r in await cur.fetchall()]
        rows.reverse()  # back to chronological
        lines = []
        for r in rows:
            who = "Client" if r["direction"] == "inbound" else "Blue Chip Informatics"
            body = (r["body_text"] or "").strip()[:600]
            lines.append(f"{who}:\n{body}")
        return "\n\n".join(lines)

    # ── Reply Drafts (Human-in-the-loop queue) ─────────────────────────────────

    async def create_reply_draft(
        self,
        conversation_id: str,
        intent_category: str,
        recipient_email: str,
        recipient_name: str = "",
        draft_subject: str = "",
        draft_body: str = "",
        client_message: str = "",
        sent_email_id: int = None,
        contact_id: int = None,
        trigger_message_id: int = None,
        requires_human: int = 1,
        status: str = "pending_review",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """INSERT INTO reply_drafts
                   (conversation_id, sent_email_id, contact_id, trigger_message_id,
                    intent_category, requires_human, status, recipient_email,
                    recipient_name, draft_subject, draft_body, client_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (conversation_id, sent_email_id, contact_id, trigger_message_id,
                 intent_category, requires_human, status, recipient_email,
                 recipient_name, draft_subject, draft_body, client_message),
            )
            await db.commit()
            return cur.lastrowid

    async def get_pending_draft_by_conversation(self, conversation_id: str) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM reply_drafts WHERE conversation_id = ? AND status = 'pending_review' "
                "ORDER BY created_at DESC LIMIT 1",
                (conversation_id,),
            )
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_pending_drafts(self) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM reply_drafts WHERE status = 'pending_review' ORDER BY created_at DESC"
            )
            return [dict(r) for r in await cur.fetchall()]

    async def get_draft(self, draft_id: int) -> Optional[dict]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM reply_drafts WHERE id = ?", (draft_id,))
            row = await cur.fetchone()
            if not row:
                return None
            draft = dict(row)
        draft["conversation"] = await self.get_conversation_messages(draft["conversation_id"])
        return draft

    async def update_draft(self, draft_id: int, draft_subject: str, draft_body: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE reply_drafts SET draft_subject = ?, draft_body = ? WHERE id = ?",
                (draft_subject, draft_body, draft_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def set_draft_attachment(self, draft_id: int, path: str, name: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE reply_drafts SET attachment_path = ?, attachment_name = ? WHERE id = ?",
                (path, name, draft_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def mark_draft_sent(self, draft_id: int, status: str = "sent") -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE reply_drafts SET status = ?, sent_at = datetime('now') WHERE id = ?",
                (status, draft_id),
            )
            await db.commit()
            return cur.rowcount > 0

    async def dismiss_draft(self, draft_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE reply_drafts SET status = 'dismissed' WHERE id = ?", (draft_id,)
            )
            await db.commit()
            return cur.rowcount > 0

    # ── Notifications ──────────────────────────────────────────────────────────

    async def create_notification(
        self,
        type: str,
        title: str = "",
        message: str = "",
        conversation_id: str = "",
        draft_id: int = None,
        contact_id: int = None,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """INSERT INTO notifications
                   (type, title, message, conversation_id, draft_id, contact_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (type, title, message, conversation_id, draft_id, contact_id),
            )
            await db.commit()
            return cur.lastrowid

    async def get_notifications(self, unread_only: bool = False, limit: int = 50) -> list:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            query = "SELECT * FROM notifications"
            if unread_only:
                query += " WHERE is_read = 0"
            query += " ORDER BY created_at DESC LIMIT ?"
            cur = await db.execute(query, (limit,))
            return [dict(r) for r in await cur.fetchall()]

    async def get_unread_notification_count(self) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("SELECT COUNT(*) FROM notifications WHERE is_read = 0")
            row = await cur.fetchone()
            return row[0] if row else 0

    async def mark_notification_read(self, notification_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,)
            )
            await db.commit()
            return cur.rowcount > 0

    async def mark_all_notifications_read(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
            await db.commit()

    async def get_contact_id_for_sent_email(self, sent_email: dict) -> Optional[int]:
        """Resolve a contact_id from a sent_email row via its transcription link."""
        tid = sent_email.get("transcription_id")
        if not tid:
            return None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            try:
                cur = await db.execute(
                    "SELECT contact_id FROM transcriptions WHERE id = ?", (tid,)
                )
                row = await cur.fetchone()
                return row["contact_id"] if row and row["contact_id"] else None
            except Exception:
                return None


db_manager = DatabaseManager()
