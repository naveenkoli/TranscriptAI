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

    # HuggingFace token — required for speaker diarization (pyannote)
    # Get a free token at https://huggingface.co/settings/tokens
    # Then add HF_TOKEN=hf_xxxx to your .env file
    hf_token: str = ""

    # OpenAI API key — used for GPT-4o-mini call summarization
    # If set, GPT-4o-mini is used; otherwise falls back to local BART model
    # Get key at https://platform.openai.com/api-keys
    openai_api_key: str = ""

    whisper_model_size: str = "large-v3"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_language: str = "en"
    whisper_beam_size: int = 5

    audio_sample_rate: int = 16000
    audio_channels: int = 1
    audio_chunk_size: int = 1024
    max_upload_size_mb: int = 2000
    supported_formats: str = "mp3,wav,m4a,aac,flac,ogg,wma,opus"
    supported_video_formats: str = "mp4,mov,mkv,webm,avi,m4v"

    noise_reduction_strength: float = 0.75
    silence_threshold_db: int = -40
    min_silence_duration_ms: int = 500

    database_url: str = "sqlite:///./transcriptai.db"
    json_export_dir: str = "./exports"

    min_confidence_score: float = 0.7
    max_retry_attempts: int = 3

    # Microsoft Graph API — email sending via Office 365
    graph_client_id: str = ""
    graph_client_secret: str = ""
    graph_tenant_id: str = ""
    graph_user_email: str = ""   # sender mailbox (e.g. manikanta.k@bcinformatics.com)

    # JWT Authentication
    jwt_secret: str = "transcriptai-change-this-secret-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24

    # Default admin account (created on first startup if no users exist)
    default_admin_email: str = "admin@bcinformatics.com"
    default_admin_password: str = "Admin@123"
    default_admin_name: str = "Administrator"

    @property
    def supported_formats_list(self) -> List[str]:
        return [f.strip() for f in self.supported_formats.split(",")]

    @property
    def supported_video_formats_list(self) -> List[str]:
        return [f.strip() for f in self.supported_video_formats.split(",")]

    @property
    def all_supported_formats_list(self) -> List[str]:
        return self.supported_formats_list + self.supported_video_formats_list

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
