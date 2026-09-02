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
from app.core.video_utils import extract_audio_from_video, is_video_file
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
            file_path = self.upload_dir / filename
            with open(file_path, "wb") as f:
                f.write(audio_bytes)
            self._log(AgentStatus.RUNNING, f"Saved mic recording: {filename}")

        if not file_path or not Path(file_path).exists():
            raise FileNotFoundError(f"Audio file not found: {file_path}")

        file_path = Path(file_path)
        original_filename = filename
        original_format = file_path.suffix.lower().lstrip(".")

        # Validate format — accept both audio and video extensions
        if original_format not in settings.all_supported_formats_list:
            raise ValueError(
                f"Unsupported format: .{original_format}. "
                f"Supported: {', '.join(settings.all_supported_formats_list)}"
            )

        # Size check before any expensive work
        file_size_mb = file_path.stat().st_size / (1024 * 1024)
        if file_size_mb > settings.max_upload_size_mb:
            raise ValueError(
                f"File too large: {file_size_mb:.1f}MB "
                f"(max: {settings.max_upload_size_mb}MB)"
            )

        # If it's a video file, extract the audio track first
        source_video_path: str | None = None
        if is_video_file(file_path):
            self._log(
                AgentStatus.RUNNING,
                f"Video file detected ({original_format}), extracting audio track..."
            )
            extracted_wav = extract_audio_from_video(
                file_path,
                output_dir=self.upload_dir / "extracted",
            )
            source_video_path = str(file_path)
            file_path = extracted_wav
            # Keep the original meeting name but switch extension to .wav
            filename = f"{Path(original_filename).stem}.wav"
            self._log(AgentStatus.RUNNING, f"Audio extracted: {extracted_wav.name}")

        ext = file_path.suffix.lower().lstrip(".")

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
            self._log(AgentStatus.RUNNING,
                      f"Will determine metadata during preprocessing for .{ext}")

        result = {
            "file_path": str(file_path),
            "filename": filename,
            "original_filename": original_filename,
            "original_format": original_format,
            "source_video_path": source_video_path,
            "format": ext,
            "file_size_mb": round(file_size_mb, 2),
            "duration": duration,
            "sample_rate": sample_rate,
            "channels": channels,
        }

        self._log(AgentStatus.RUNNING,
                  f"Ingested: {original_filename} ({original_format}, {file_size_mb:.1f}MB)")
        return result
