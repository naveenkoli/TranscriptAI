"""Diarization Agent — identifies Speaker 1, Speaker 2, etc. using pyannote.audio."""

import asyncio
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus


# ── Lazy model singleton ──────────────────────────────────────────────────────
_diarization_pipeline = None


def _get_diarization_pipeline():
    """Load pyannote speaker-diarization-3.1 once and cache it.

    Requires:
      1. A HuggingFace access token (read permissions)
      2. Accept the model terms at:
         https://huggingface.co/pyannote/speaker-diarization-3.1
         https://huggingface.co/pyannote/segmentation-3.0

    Set HF_TOKEN=<your_token> in your .env file.
    """
    global _diarization_pipeline
    if _diarization_pipeline is None:
        import os
        from pyannote.audio import Pipeline
        from config.settings import settings

        # Read token: settings.hf_token (from .env) OR os.environ HF_TOKEN
        token = settings.hf_token or os.environ.get("HF_TOKEN", "").strip()
        if not token:
            raise RuntimeError(
                "HF_TOKEN not set. Add HF_TOKEN=hf_xxxx to your .env file. "
                "Get a free token at https://huggingface.co/settings/tokens "
                "then accept model terms at "
                "https://huggingface.co/pyannote/speaker-diarization-3.1"
            )

        logger.info("Loading pyannote/speaker-diarization-3.1 (CPU)...")
        _diarization_pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            token=token,                # pyannote 4.x: 'token' replaces 'use_auth_token'
        )
        logger.info("DiarizationModel loaded successfully.")
    return _diarization_pipeline


# ── Helpers ───────────────────────────────────────────────────────────────────

def _assign_speaker(seg_start: float, seg_end: float, diarization) -> str:
    """Return the speaker with the most overlap for a given time window."""
    overlap: dict[str, float] = {}
    for turn, _, speaker in diarization.itertracks(yield_label=True):
        o_start = max(seg_start, turn.start)
        o_end   = min(seg_end,   turn.end)
        if o_end > o_start:
            overlap[speaker] = overlap.get(speaker, 0.0) + (o_end - o_start)
    if not overlap:
        return "SPEAKER_00"
    return max(overlap, key=overlap.get)


def _friendly_label(raw: str, index_map: dict) -> str:
    """Convert 'SPEAKER_00' → 'Speaker 1', 'SPEAKER_01' → 'Speaker 2', etc."""
    if raw not in index_map:
        index_map[raw] = len(index_map) + 1
    return f"Speaker {index_map[raw]}"


def _diarize_sync(audio_path: str, segments: list) -> list:
    """Run diarization synchronously (called inside an executor thread).

    Uses soundfile to load audio — bypasses broken torchcodec/torchaudio on Windows.
    pyannote accepts a {'waveform': (channel, time) tensor, 'sample_rate': int} dict.
    """
    import soundfile as sf
    import torch

    pipeline = _get_diarization_pipeline()

    # Load audio with soundfile (pure C lib, no torchcodec dependency)
    data, sample_rate = sf.read(audio_path, dtype="float32", always_2d=True)
    # soundfile gives (samples, channels) → transpose to (channels, samples)
    waveform = torch.tensor(data.T)                 # shape: (channels, time)

    # Resample to 16kHz if needed
    if sample_rate != 16000:
        import torchaudio.functional as F
        waveform = F.resample(waveform, sample_rate, 16000)
        sample_rate = 16000

    audio_dict = {"waveform": waveform, "sample_rate": sample_rate}
    diarize_output = pipeline(audio_dict)

    # pyannote 4.x returns DiarizeOutput dataclass with these fields:
    #   .speaker_diarization            — full annotation (may have overlaps)
    #   .exclusive_speaker_diarization  — no overlaps, best for Whisper alignment
    # Older versions return an Annotation directly (has .itertracks directly)
    if hasattr(diarize_output, "exclusive_speaker_diarization"):
        diarization = diarize_output.exclusive_speaker_diarization
    elif hasattr(diarize_output, "speaker_diarization"):
        diarization = diarize_output.speaker_diarization
    else:
        diarization = diarize_output   # legacy: Annotation returned directly

    index_map: dict = {}
    result = []

    for seg in segments:
        raw_speaker = _assign_speaker(seg.start, seg.end, diarization)
        result.append({
            "speaker": _friendly_label(raw_speaker, index_map),
            "text":    seg.text.strip(),
            "start":   round(seg.start, 2),
            "end":     round(seg.end,   2),
        })

    # Merge consecutive segments from the same speaker
    merged = []
    for item in result:
        if merged and merged[-1]["speaker"] == item["speaker"]:
            merged[-1]["text"] += " " + item["text"]
            merged[-1]["end"]   = item["end"]
        else:
            merged.append(dict(item))

    return merged


# ── Agent ─────────────────────────────────────────────────────────────────────

class DiarizationAgent(BaseAgent):
    """
    Identifies speakers in a multi-speaker audio recording.

    Input:  dict with 'transcription' (TranscriptionResult) and 'file_path' / 'audio_path'
    Output: same dict with 'speaker_transcript' list added to transcription result

    Requires HF_TOKEN in environment for pyannote/speaker-diarization-3.1.
    """

    def __init__(self):
        super().__init__("DiarizationAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        from app.core.models import TranscriptionResult

        result: TranscriptionResult = input_data["transcription"]

        if not result.segments:
            self._log(AgentStatus.RUNNING, "No segments to diarize — skipping")
            result.speaker_transcript = []
            return input_data

        # Resolve audio path — check multiple keys the pipeline may provide
        audio_path = (
            input_data.get("processed_path")
            or input_data.get("file_path")
            or input_data.get("audio_path")
        )

        if not audio_path:
            self._log(AgentStatus.FAILED, "No audio path found — skipping diarization")
            result.speaker_transcript = []
            return input_data

        self._log(
            AgentStatus.RUNNING,
            f"Diarizing {len(result.segments)} segments from {audio_path}..."
        )

        try:
            loop = asyncio.get_running_loop()
            raw_turns = await loop.run_in_executor(
                None, _diarize_sync, audio_path, result.segments
            )
            # Convert plain dicts → DiarizationSegment Pydantic models
            from app.core.models import DiarizationSegment
            result.speaker_transcript = [DiarizationSegment(**t) for t in raw_turns]
            self._log(
                AgentStatus.SUCCESS,
                f"Diarization complete: {len(result.speaker_transcript)} speaker turns detected"
            )
        except RuntimeError as e:
            msg = str(e)
            if "HF_TOKEN" in msg or "huggingface" in msg.lower():
                # Token missing — expected soft failure
                logger.warning(f"DiarizationAgent skipped (no token): {e}")
                self._log(AgentStatus.FAILED, f"Skipped: {e}")
            else:
                # Real runtime error (audio decode, inference, etc.)
                logger.error(f"DiarizationAgent runtime error: {e}")
                self._log(AgentStatus.FAILED, f"Error: {e}")
            result.speaker_transcript = []
        except Exception as e:
            logger.error(f"DiarizationAgent error: {e}")
            self._log(AgentStatus.FAILED, f"Error: {e}")
            result.speaker_transcript = []

        return {**input_data, "transcription": result}

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        return kwargs
