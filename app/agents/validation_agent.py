"""Validation Agent — quality checks on transcription results."""

from typing import Any
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus, TranscriptionResult
from config.settings import settings


class ValidationAgent(BaseAgent):
    """Validates transcription quality: confidence, segment integrity, text checks."""

    def __init__(self):
        super().__init__("ValidationAgent")
        self.min_confidence = settings.min_confidence_score

    async def process(self, input_data: dict, **kwargs) -> dict:
        """
        Input: dict from TranscriptionAgent with 'transcription' (TranscriptionResult)
        Output: dict with validated transcription and quality report
        """
        result: TranscriptionResult = input_data["transcription"]

        self._log(AgentStatus.RUNNING,
                  f"Validating {len(result.segments)} segments")

        issues = []
        warnings = []

        # Check 1: Empty transcription
        if not result.full_text.strip():
            issues.append("Transcription is empty — no speech detected")

        # Check 2: Average confidence — hard-fail only below 0.4; warn between 0.4 and threshold
        if result.avg_confidence < 0.4:
            issues.append(
                f"Very low confidence: {result.avg_confidence:.2f} "
                f"(minimum acceptable: 0.4)"
            )
        elif result.avg_confidence < self.min_confidence:
            warnings.append(
                f"Below target confidence: {result.avg_confidence:.2f} "
                f"(target: {self.min_confidence})"
            )

        # Check 3: Per-segment confidence (use absolute floor 0.32 for hard-fail)
        low_conf_segments = []
        for seg in result.segments:
            if seg.confidence < 0.32:
                low_conf_segments.append(seg.id)

        if low_conf_segments:
            pct = len(low_conf_segments) / max(len(result.segments), 1) * 100
            if pct > 50:
                issues.append(
                    f"{pct:.0f}% of segments have very low confidence "
                    f"({len(low_conf_segments)}/{len(result.segments)})"
                )
            else:
                warnings.append(
                    f"{len(low_conf_segments)} segments have low confidence"
                )

        # Check 4: Segment continuity (no big gaps)
        for i in range(1, len(result.segments)):
            gap = result.segments[i].start - result.segments[i - 1].end
            if gap > 10:  # More than 10s gap
                warnings.append(
                    f"Large gap ({gap:.1f}s) between segments "
                    f"{result.segments[i-1].id} and {result.segments[i].id}"
                )

        # Check 5: Repetition detection
        if len(result.segments) > 2:
            texts = [s.text.lower().strip() for s in result.segments]
            for i in range(1, len(texts)):
                if texts[i] == texts[i - 1] and len(texts[i]) > 10:
                    warnings.append(
                        f"Repeated text in segments {i-1} and {i}"
                    )

        # Check 6: Reasonable duration ratio
        if result.duration > 0 and result.processing_time > 0:
            ratio = result.processing_time / result.duration
            if ratio > 5:
                warnings.append(
                    f"Slow processing: {ratio:.1f}x realtime"
                )

        # Determine pass/fail
        passed = len(issues) == 0

        quality_report = {
            "passed": passed,
            "issues": issues,
            "warnings": warnings,
            "segments_count": len(result.segments),
            "avg_confidence": result.avg_confidence,
            "low_confidence_segments": len(low_conf_segments),
            "duration": result.duration,
        }

        if not passed:
            self._log(AgentStatus.RUNNING,
                      f"Validation FAILED: {'; '.join(issues)}")
            raise ValueError(
                f"Quality check failed: {'; '.join(issues)}"
            )

        if warnings:
            self._log(AgentStatus.RUNNING,
                      f"Passed with warnings: {'; '.join(warnings)}")
        else:
            self._log(AgentStatus.RUNNING, "Validation passed")

        return {
            **input_data,
            "quality_report": quality_report
        }
