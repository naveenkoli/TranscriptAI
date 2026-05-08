"""Ingestion Agent — handles audio file intake and format detection."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import soundfile as sf
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus, AudioFormat
from config.settings import settings


class IngestionAgent(BaseAgent):
    """Validates, detects format, and prepares audio files for the pipeline."""

    MIME_MAP = {
        "audio/mpeg": AudioFormat.MP3,
        "audio/mp3": AudioFormat.MP3,
        "audio/wav": AudioFormat.WAV,
        "audio/x-wav": AudioFormat.WAV,
        "audio/mp4": AudioFormat.M4A,
        "audio/x-m4a": AudioFormat.M4A,
        "audio/aac": AudioFormat.AAC,
        "audio/flac": AudioFormat.FLAC,
        "audio/x-flac": AudioFormat.FLAC,
        "audio/ogg": AudioFormat.OGG,
        "audio/x-ms-wma": AudioFormat.WMA,
        "audio/opus": AudioFormat.OPUS,
    }

    def __init__(self):
        super().__init__("IngestionAgent")
        self.upload_dir = Path("uploads")
        self.upload_dir.mkdir(exist_ok=True)

    async def process(self, input_data: Any, **kwargs) -> dict:
        """
        Input: dict with 'file_path' or 'audio_bytes' + 'filename'
        Output: dict with validated file path and metadata
        """
        file_path = input_data.get("file_path")
        audio_bytes = input_data.get("audio_bytes")
        filename = input_data.get("filename", "recording.wav")

        if audio_bytes:
            # Save microphone recording
            file_path = self.upload_dir / filename
            with open(file_path, "wb") as f:
                f.write(audio_bytes)
            self._log(AgentStatus.RUNNING, f"Saved mic recording: {filename}")

        if not file_path or not Path(file_path).exists():
            raise FileNotFoundError(f"Audio file not found: {file_path}")

        file_path = Path(file_path)

        # Validate format
        ext = file_path.suffix.lower().lstrip(".")
        if ext not in settings.supported_formats_list:
            raise ValueError(
                f"Unsupported format: .{ext}. "
                f"Supported: {', '.join(settings.supported_formats_list)}"
            )

        # Get file info
        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        if file_size_mb > settings.max_upload_size_mb:
            raise ValueError(
                f"File too large: {file_size_mb:.1f}MB "
                f"(max: {settings.max_upload_size_mb}MB)"
            )

        # Try to read audio metadata
        duration = 0.0
        sample_rate = 0
        channels = 0
        try:
            info = sf.info(str(file_path))
            duration = info.duration
            sample_rate = info.samplerate
            channels = info.channels
        except Exception:
            # For formats soundfile can't read directly (mp3 etc),
            # duration will be determined during preprocessing
            self._log(AgentStatus.RUNNING,
                      f"Will determine metadata during preprocessing for .{ext}")

        result = {
            "file_path": str(file_path),
            "filename": filename,
            "format": ext,
            "file_size_mb": round(file_size_mb, 2),
            "duration": duration,
            "sample_rate": sample_rate,
            "channels": channels,
        }

        self._log(AgentStatus.RUNNING,
                  f"Ingested: {filename} ({ext}, {file_size_mb:.1f}MB)")
        return result
