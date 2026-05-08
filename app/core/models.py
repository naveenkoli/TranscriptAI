"""Data models for TranscriptAI pipeline."""

from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime
from enum import Enum


class AudioFormat(str, Enum):
    MP3 = "mp3"
    WAV = "wav"
    M4A = "m4a"
    AAC = "aac"
    FLAC = "flac"
    OGG = "ogg"
    WMA = "wma"
    OPUS = "opus"


class AgentStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


class TranscriptionSegment(BaseModel):
    id: int
    start: float
    end: float
    text: str
    confidence: float = 0.0
    words: Optional[List[dict]] = None


class TranscriptionResult(BaseModel):
    id: Optional[int] = None
    filename: str
    language: str = "en"
    duration: float = 0.0
    segments: List[TranscriptionSegment] = []
    full_text: str = ""
    avg_confidence: float = 0.0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    processing_time: float = 0.0
    model_used: str = "large-v3"
    status: str = "completed"


class PreprocessingResult(BaseModel):
    original_path: str
    processed_path: str
    original_duration: float
    processed_duration: float
    noise_reduced: bool = True
    silence_removed: bool = True
    resampled: bool = True
    sample_rate: int = 16000


class AgentLog(BaseModel):
    agent_name: str
    status: AgentStatus
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    retry_count: int = 0
    details: Optional[dict] = None


class PipelineState(BaseModel):
    job_id: str
    current_agent: str = ""
    status: AgentStatus = AgentStatus.IDLE
    logs: List[AgentLog] = []
    result: Optional[TranscriptionResult] = None
    error: Optional[str] = None
    progress: float = 0.0


class AudioUploadResponse(BaseModel):
    job_id: str
    message: str
    status: str


class TranscriptionListItem(BaseModel):
    id: int
    filename: str
    duration: float
    language: str
    avg_confidence: float
    created_at: str
    status: str
