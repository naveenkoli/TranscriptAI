"""TranscriptAI configuration management."""

from pydantic_settings import BaseSettings
from pathlib import Path
from typing import List


class Settings(BaseSettings):
    app_name: str = "TranscriptAI"
    app_version: str = "1.0.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000

    whisper_model_size: str = "large-v3"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_language: str = "en"
    whisper_beam_size: int = 5

    audio_sample_rate: int = 16000
    audio_channels: int = 1
    audio_chunk_size: int = 1024
    max_upload_size_mb: int = 500
    supported_formats: str = "mp3,wav,m4a,aac,flac,ogg,wma,opus"

    noise_reduction_strength: float = 0.75
    silence_threshold_db: int = -40
    min_silence_duration_ms: int = 500

    database_url: str = "sqlite:///./transcriptai.db"
    json_export_dir: str = "./exports"

    min_confidence_score: float = 0.7
    max_retry_attempts: int = 3

    @property
    def supported_formats_list(self) -> List[str]:
        return [f.strip() for f in self.supported_formats.split(",")]

    @property
    def db_path(self) -> Path:
        return Path(self.database_url.replace("sqlite:///", ""))

    @property
    def export_path(self) -> Path:
        p = Path(self.json_export_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
