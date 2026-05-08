"""SQLite + JSON database manager for TranscriptAI."""

import aiosqlite
import json
from pathlib import Path
from datetime import datetime
from typing import List, Optional
from loguru import logger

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
                    status TEXT DEFAULT 'completed'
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
            await db.commit()
        logger.info("Database initialized successfully")

    async def save_transcription(self, result: TranscriptionResult) -> int:
        """Save transcription result to SQLite and JSON."""
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """INSERT INTO transcriptions
                   (filename, language, duration, full_text, avg_confidence,
                    processing_time, model_used, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    result.filename, result.language, result.duration,
                    result.full_text, result.avg_confidence,
                    result.processing_time, result.model_used, result.status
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
            "id": transcription_id,
            "filename": result.filename,
            "language": result.language,
            "duration": result.duration,
            "full_text": result.full_text,
            "avg_confidence": result.avg_confidence,
            "created_at": result.created_at.isoformat(),
            "processing_time": result.processing_time,
            "model_used": result.model_used,
            "status": result.status,
            "segments": [
                {
                    "id": s.id,
                    "start": s.start,
                    "end": s.end,
                    "text": s.text,
                    "confidence": s.confidence,
                    "words": s.words or []
                }
                for s in result.segments
            ]
        }

        json_path = self.export_path / f"transcription_{transcription_id}.json"
        json_path.write_text(json.dumps(json_data, indent=2, ensure_ascii=False))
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
                "SELECT id, filename, duration, language, avg_confidence, created_at, status "
                "FROM transcriptions ORDER BY created_at DESC"
            )
            rows = await cursor.fetchall()
            return [
                TranscriptionListItem(
                    id=r["id"],
                    filename=r["filename"],
                    duration=r["duration"],
                    language=r["language"],
                    avg_confidence=r["avg_confidence"],
                    created_at=r["created_at"],
                    status=r["status"]
                )
                for r in rows
            ]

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


db_manager = DatabaseManager()
