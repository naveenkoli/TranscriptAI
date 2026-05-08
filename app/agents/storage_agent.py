"""Storage Agent — persists transcription results to SQLite and JSON."""

from typing import Any
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus, TranscriptionResult
from app.db.database import db_manager


class StorageAgent(BaseAgent):
    """Saves validated transcriptions to SQLite database and exports JSON."""

    def __init__(self):
        super().__init__("StorageAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        """
        Input: dict from ValidationAgent with 'transcription' and 'quality_report'
        Output: dict with transcription_id and export paths
        """
        result: TranscriptionResult = input_data["transcription"]
        quality = input_data.get("quality_report", {})

        self._log(AgentStatus.RUNNING,
                  f"Saving transcription: {result.filename}")

        # Save to SQLite + JSON
        transcription_id = await db_manager.save_transcription(result)

        self._log(AgentStatus.RUNNING,
                  f"Saved to DB with ID #{transcription_id}")

        return {
            **input_data,
            "transcription_id": transcription_id,
            "stored": True,
            "json_path": f"exports/transcription_{transcription_id}.json"
        }
