"""Orchestrator Agent — coordinates the multi-agent pipeline."""

import uuid
import time
import asyncio
from typing import Any, Dict, Optional, Callable
from loguru import logger

from app.agents.ingestion_agent import IngestionAgent
from app.agents.preprocessor_agent import PreprocessorAgent
from app.agents.transcription_agent import TranscriptionAgent
from app.agents.validation_agent import ValidationAgent
from app.agents.storage_agent import StorageAgent
from app.core.models import AgentStatus, PipelineState
from app.db.database import db_manager


class OrchestratorAgent:
    """
    Central coordinator for the TranscriptAI pipeline.
    Routes tasks through agents with fallback loops and progress tracking.
    """

    def __init__(self):
        self.ingestion = IngestionAgent()
        self.preprocessor = PreprocessorAgent()
        self.transcription = TranscriptionAgent()
        self.validation = ValidationAgent()
        self.storage = StorageAgent()

        # Track active jobs
        self.jobs: Dict[str, PipelineState] = {}

    async def run_pipeline(
        self,
        input_data: dict,
        progress_callback: Optional[Callable] = None
    ) -> PipelineState:
        """
        Execute the full transcription pipeline.

        Args:
            input_data: dict with 'file_path' or 'audio_bytes' + 'filename'
            progress_callback: async function(job_id, progress, message)

        Returns:
            PipelineState with final results
        """
        job_id = str(uuid.uuid4())[:8]
        state = PipelineState(job_id=job_id)
        self.jobs[job_id] = state

        async def update(agent: str, progress: float, message: str):
            state.current_agent = agent
            state.progress = progress
            if progress_callback:
                await progress_callback(job_id, progress, message)

        start_time = time.time()

        try:
            # === Stage 1: Ingestion ===
            await update("IngestionAgent", 0.1, "Validating audio file...")
            state.current_agent = "IngestionAgent"
            state.status = AgentStatus.RUNNING
            ingestion_result = await self.ingestion.execute(input_data)
            await self._log_agent(job_id, self.ingestion)

            # === Stage 2: Preprocessing ===
            await update("PreprocessorAgent", 0.3,
                         "Removing noise and silence...")
            state.current_agent = "PreprocessorAgent"
            preprocessed = await self.preprocessor.execute(ingestion_result)
            await self._log_agent(job_id, self.preprocessor)

            # === Stage 3: Transcription ===
            await update("TranscriptionAgent", 0.5,
                         "Transcribing with Faster-Whisper...")
            state.current_agent = "TranscriptionAgent"
            transcribed = await self.transcription.execute(preprocessed)
            await self._log_agent(job_id, self.transcription)

            # === Stage 4: Validation ===
            await update("ValidationAgent", 0.8,
                         "Validating transcription quality...")
            state.current_agent = "ValidationAgent"
            validated = await self.validation.execute(transcribed)
            await self._log_agent(job_id, self.validation)

            # === Stage 5: Storage ===
            await update("StorageAgent", 0.9,
                         "Saving to database...")
            state.current_agent = "StorageAgent"
            stored = await self.storage.execute(validated)
            await self._log_agent(job_id, self.storage)

            # Finalize
            total_time = time.time() - start_time
            result = stored["transcription"]
            result.processing_time = round(total_time, 2)

            state.result = result
            state.status = AgentStatus.SUCCESS
            state.progress = 1.0

            await update("Complete", 1.0,
                         f"Done in {total_time:.1f}s — "
                         f"{len(result.segments)} segments transcribed")

            logger.info(
                f"Pipeline {job_id} completed: {result.filename} "
                f"({total_time:.1f}s, {result.avg_confidence:.2f} confidence)"
            )

        except Exception as e:
            state.status = AgentStatus.FAILED
            state.error = str(e)
            logger.error(f"Pipeline {job_id} failed: {e}")
            await update("Error", state.progress, f"Failed: {str(e)}")

        return state

    async def _log_agent(self, job_id: str, agent):
        """Persist agent logs to database."""
        for log in agent.logs:
            await db_manager.save_pipeline_log(
                job_id=job_id,
                agent_name=log.agent_name,
                status=log.status.value,
                message=log.message,
                retry_count=log.retry_count,
                details=log.details
            )
        agent.logs.clear()

    def get_job(self, job_id: str) -> Optional[PipelineState]:
        return self.jobs.get(job_id)


# Singleton orchestrator
orchestrator = OrchestratorAgent()
