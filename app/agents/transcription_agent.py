"""Transcription Agent — Faster-Whisper (CTranslate2, INT8).

Two model tiers:
  - get_live_model()  → 'tiny' — ultra-fast for real-time live streaming chunks
  - get_model()       → settings.whisper_model_size — high-quality for uploads & final transcripts
"""

import os
import time
from typing import Any, Optional
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus, TranscriptionSegment, TranscriptionResult
from config.settings import settings


# Lazy-loaded model cache
_model = None       # High-quality model (distil-large-v3 or configured)
_live_model = None  # Fast tiny model for live chunk-by-chunk streaming


def _get_cpu_threads(cap: int = 8) -> int:
    """Return the number of CPU threads to use, capped at `cap`."""
    return min(os.cpu_count() or 4, cap)


def _setup_hf_env():
    """Disable HuggingFace symlinks (fixes WinError 1314 on Windows)."""
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_CREATION"] = "1"
    os.environ["HUGGINGFACE_HUB_VERBOSITY"] = "error"


def get_model():
    """Lazy-load and cache the high-quality Faster-Whisper model.

    Uses all available CPU threads (capped at 8) for fastest inference.
    """
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        threads = _get_cpu_threads(8)
        logger.info(
            f"Loading Faster-Whisper model: {settings.whisper_model_size} "
            f"(device={settings.whisper_device}, compute={settings.whisper_compute_type}, "
            f"cpu_threads={threads})"
        )
        _setup_hf_env()
        model_dir = os.path.join(os.getcwd(), "models")
        os.makedirs(model_dir, exist_ok=True)

        try:
            _model = WhisperModel(
                settings.whisper_model_size,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
                cpu_threads=threads,
                num_workers=1,
                download_root=model_dir,
                local_files_only=False,
            )
            logger.info(f"High-quality model ({settings.whisper_model_size}) loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load high-quality model: {e}")
            raise
    return _model


def get_live_model():
    """Lazy-load and cache the tiny Whisper model for real-time live streaming.

    'tiny' (~39 MB, int8) runs ~0.3-0.5s per 3s audio chunk on a CPU —
    fast enough to stay real-time on an i5 without a GPU.
    Uses half the available threads so the large model can still run concurrently.
    """
    global _live_model
    if _live_model is None:
        from faster_whisper import WhisperModel

        threads = _get_cpu_threads(4)  # half-cores for tiny; large model gets the other half
        logger.info(
            f"Loading live Whisper model: tiny "
            f"(device=cpu, compute=int8, cpu_threads={threads})"
        )
        _setup_hf_env()
        model_dir = os.path.join(os.getcwd(), "models")
        os.makedirs(model_dir, exist_ok=True)

        try:
            _live_model = WhisperModel(
                "tiny",
                device="cpu",
                compute_type="int8",
                cpu_threads=threads,
                num_workers=1,
                download_root=model_dir,
                local_files_only=False,
            )
            logger.info("Live model (tiny) loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load live model: {e}")
            raise
    return _live_model


class TranscriptionAgent(BaseAgent):
    """Runs Faster-Whisper inference on preprocessed audio."""

    def __init__(self):
        super().__init__("TranscriptionAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        """
        Input: dict from PreprocessorAgent with 'processed_path'
        Output: dict with TranscriptionResult
        """
        processed_path = input_data.get("processed_path", input_data.get("file_path"))
        filename = input_data.get("filename", "unknown")

        beam_size = kwargs.get("beam_size", settings.whisper_beam_size)
        language = kwargs.get("language", settings.whisper_language)

        self._log(AgentStatus.RUNNING,
                  f"Transcribing: {filename} (beam={beam_size}, lang={language})")

        start_time = time.time()

        model = get_model()

        segments_iter, info = model.transcribe(
            processed_path,
            beam_size=beam_size,
            language=language if language != "auto" else None,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=500,
                speech_pad_ms=300,
            ),
            condition_on_previous_text=True,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
            compression_ratio_threshold=2.4,
        )

        # Collect segments
        transcription_segments = []
        full_text_parts = []
        total_confidence = 0.0

        for idx, seg in enumerate(segments_iter):
            words = []
            if seg.words:
                words = [
                    {
                        "word": w.word,
                        "start": round(w.start, 3),
                        "end": round(w.end, 3),
                        "probability": round(w.probability, 4)
                    }
                    for w in seg.words
                ]

            confidence = seg.avg_logprob
            # Convert log prob to a 0-1 confidence score
            import math
            confidence_score = math.exp(confidence) if confidence < 0 else confidence

            ts = TranscriptionSegment(
                id=idx,
                start=round(seg.start, 3),
                end=round(seg.end, 3),
                text=seg.text.strip(),
                confidence=round(confidence_score, 4),
                words=words
            )
            transcription_segments.append(ts)
            full_text_parts.append(seg.text.strip())
            total_confidence += confidence_score

        processing_time = time.time() - start_time

        avg_confidence = (
            total_confidence / len(transcription_segments)
            if transcription_segments else 0.0
        )

        result = TranscriptionResult(
            filename=filename,
            language=info.language if info else language,
            duration=input_data.get("processed_duration",
                                    input_data.get("duration", 0.0)),
            segments=transcription_segments,
            full_text=" ".join(full_text_parts),
            avg_confidence=round(avg_confidence, 4),
            processing_time=round(processing_time, 2),
            model_used=settings.whisper_model_size,
            status="completed"
        )

        self._log(
            AgentStatus.RUNNING,
            f"Transcribed {len(transcription_segments)} segments in "
            f"{processing_time:.1f}s (confidence: {avg_confidence:.2f})"
        )

        return {**input_data, "transcription": result}

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        """Increase beam size and relax thresholds on retry."""
        kwargs["beam_size"] = min(10, settings.whisper_beam_size + 2 * retry_num)
        if retry_num >= 2:
            kwargs["language"] = "auto"  # Try auto-detect on later retries
        logger.info(f"Retry #{retry_num}: beam_size={kwargs['beam_size']}")
        return kwargs
