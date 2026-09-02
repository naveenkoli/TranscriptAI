"""Orchestrator Agent — coordinates the full multi-agent pipeline."""

import uuid
import time
import asyncio
from typing import Any, Dict, Optional, Callable
from loguru import logger

from app.agents.ingestion_agent import IngestionAgent
from app.agents.preprocessor_agent import PreprocessorAgent
from app.agents.transcription_agent import TranscriptionAgent
from app.agents.validation_agent import ValidationAgent
from app.agents.refinement_agent import RefinementAgent
from app.agents.summary_agent import SummaryAgent
from app.agents.sentiment_agent import SentimentAgent
from app.agents.diarization_agent import DiarizationAgent
from app.agents.sales_intelligence_agent import SalesIntelligenceAgent
from app.agents.storage_agent import StorageAgent
from app.agents.customer_intelligence_agent import customer_intelligence_agent
from app.core.models import AgentStatus, PipelineState
from app.db.database import db_manager


class OrchestratorAgent:
    """
    Central coordinator for the TranscriptAI pipeline.

    Stage order:
      1. IngestionAgent          — validate & read audio file
      2. PreprocessorAgent       — noise reduction, silence removal
      3. TranscriptionAgent      — Faster-Whisper
      4. ValidationAgent         — confidence gating
      5. RefinementAgent         — grammar correction
      6. [PARALLEL] SummaryAgent + SentimentAgent + DiarizationAgent
      7. SalesIntelligenceAgent  — stage/intent/objections (uses speaker transcript)
      8. StorageAgent            — SQLite + JSON export
    """

    def __init__(self):
        self.ingestion          = IngestionAgent()
        self.preprocessor       = PreprocessorAgent()
        self.transcription      = TranscriptionAgent()
        self.validation         = ValidationAgent()
        self.refinement         = RefinementAgent()
        self.summary            = SummaryAgent()
        self.sentiment          = SentimentAgent()
        self.diarization        = DiarizationAgent()
        self.sales_intelligence = SalesIntelligenceAgent()
        self.storage            = StorageAgent()

        # Track active jobs
        self.jobs: Dict[str, PipelineState] = {}

    async def run_pipeline(
        self,
        input_data: dict,
        progress_callback: Optional[Callable] = None
    ) -> PipelineState:
        """
        Execute the full transcription + NLP analysis pipeline.

        Args:
            input_data: dict with 'file_path' or 'audio_bytes' + 'filename'
            progress_callback: async function(job_id, progress, message)

        Returns:
            PipelineState with final results
        """
        job_id = str(uuid.uuid4())[:8]
        state  = PipelineState(job_id=job_id)
        self.jobs[job_id] = state

        async def update(agent: str, progress: float, message: str):
            state.current_agent = agent
            state.progress      = progress
            if progress_callback:
                await progress_callback(job_id, progress, message)

        start_time = time.time()

        try:
            # ── Stage 1: Ingestion ─────────────────────────────────────────
            await update("IngestionAgent", 0.05, "Validating audio file...")
            state.status = AgentStatus.RUNNING
            ingestion_result = await self.ingestion.execute(input_data)
            await self._log_agent(job_id, self.ingestion)

            # ── Stage 2: Preprocessing ─────────────────────────────────────
            await update("PreprocessorAgent", 0.15, "Removing noise and silence...")
            preprocessed = await self.preprocessor.execute(ingestion_result)
            await self._log_agent(job_id, self.preprocessor)

            # ── Stage 3: Transcription ─────────────────────────────────────
            await update("TranscriptionAgent", 0.30, "Transcribing with Faster-Whisper...")
            transcribed = await self.transcription.execute(preprocessed)
            await self._log_agent(job_id, self.transcription)

            # ── Stage 4: Validation ────────────────────────────────────────
            await update("ValidationAgent", 0.55, "Validating transcription quality...")
            validated = await self.validation.execute(transcribed)
            await self._log_agent(job_id, self.validation)

            # ── Stage 5: Refinement ────────────────────────────────────────
            await update("RefinementAgent", 0.65, "Refining and correcting transcript...")
            refined = await self.refinement.execute(validated)
            await self._log_agent(job_id, self.refinement)

            # ── Stage 6: Summary + Sentiment + Diarization in PARALLEL ─────────────
            await update(
                "Analysis", 0.75,
                "Running Summary, Sentiment & Speaker Diarization in parallel..."
            )

            summary_task     = asyncio.create_task(self.summary.execute(refined))
            sentiment_task   = asyncio.create_task(self.sentiment.execute(refined))
            diarization_task = asyncio.create_task(self.diarization.execute(refined))

            # Wait for all three to complete
            summary_result, sentiment_result, diarization_result = await asyncio.gather(
                summary_task, sentiment_task, diarization_task
            )

            await self._log_agent(job_id, self.summary)
            await self._log_agent(job_id, self.sentiment)
            await self._log_agent(job_id, self.diarization)

            # Merge all three outputs back into one result
            merged_result = summary_result
            merged_transcription = merged_result["transcription"]

            # Copy sentiment fields
            sentiment_transcription = sentiment_result["transcription"]
            merged_transcription.sentiment          = sentiment_transcription.sentiment
            merged_transcription.sentiment_score    = sentiment_transcription.sentiment_score
            merged_transcription.flagged_for_review = sentiment_transcription.flagged_for_review

            # Copy diarization field
            diarization_transcription = diarization_result["transcription"]
            merged_transcription.speaker_transcript = diarization_transcription.speaker_transcript

            merged_result["transcription"] = merged_transcription

            # ── Stage 7: Sales Intelligence ────────────────────────────────
            await update("SalesIntelligenceAgent", 0.88,
                         "Analysing sales stage and intent...")
            sales_result = await self.sales_intelligence.execute(merged_result)
            await self._log_agent(job_id, self.sales_intelligence)
            merged_result = sales_result

            # ── Stage 8: Storage ───────────────────────────────────────────
            await update("StorageAgent", 0.94, "Saving to database...")
            stored = await self.storage.execute(merged_result)
            await self._log_agent(job_id, self.storage)

            # ── Stage 9: Customer Intelligence ────────────────────────────
            await update("CustomerIntelligenceAgent", 0.97, "Classifying customer...")
            try:
                result_pre = stored["transcription"]
                intel = await customer_intelligence_agent.process_call(
                    filename=ingestion_result.get("original_filename", result_pre.filename),
                    transcription_id=result_pre.id,
                    company_name=result_pre.customer_company or "",
                    contact_name=result_pre.receiver_name or "",
                    caller_name=result_pre.caller_name or "",
                    summary=result_pre.summary or "",
                    full_text=result_pre.full_text or "",
                )
                logger.info(
                    f"Pipeline {job_id} — customer: {intel['customer_type']} "
                    f"| opp: {intel.get('discussed_opportunity')} "
                    f"| next pitch: {intel.get('next_pitch')}"
                )
            except Exception as e:
                logger.warning(f"CustomerIntelligenceAgent skipped: {e}")

            # Finalize
            total_time = time.time() - start_time
            result     = stored["transcription"]
            result.processing_time = round(total_time, 2)

            state.result   = result
            state.status   = AgentStatus.SUCCESS
            state.progress = 1.0

            sentiment_label = result.sentiment or "N/A"
            stage_label     = result.lead_stage  or "N/A"
            await update(
                "Complete", 1.0,
                f"Done in {total_time:.1f}s — "
                f"{len(result.segments)} segments — "
                f"Sentiment: {sentiment_label} — "
                f"Stage: {stage_label}"
            )

            logger.info(
                f"Pipeline {job_id} completed: {result.filename} "
                f"({total_time:.1f}s | confidence: {result.avg_confidence:.2f} | "
                f"sentiment: {sentiment_label} | stage: {stage_label})"
            )

        except Exception as e:
            state.status = AgentStatus.FAILED
            state.error  = str(e)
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
