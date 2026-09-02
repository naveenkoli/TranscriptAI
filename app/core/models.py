"""Data models for TranscriptAI pipeline."""

from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime
from enum import Enum


class UserRole(str, Enum):
    ADMIN   = "admin"
    MANAGER = "manager"
    REP     = "rep"


class UserCreate(BaseModel):
    name:     str
    email:    str
    password: str
    role:     UserRole = UserRole.REP


class UserPublic(BaseModel):
    id:         int
    name:       str
    email:      str
    role:       str
    created_at: str


class SentimentLabel(str, Enum):
    POSITIVE = "Positive"
    NEGATIVE = "Negative"
    NEUTRAL  = "Neutral"


class AudioFormat(str, Enum):
    MP3 = "mp3"
    WAV = "wav"
    M4A = "m4a"
    AAC = "aac"
    FLAC = "flac"
    OGG = "ogg"
    WMA = "wma"
    OPUS = "opus"


class VideoFormat(str, Enum):
    MP4 = "mp4"
    MOV = "mov"
    MKV = "mkv"
    WEBM = "webm"
    AVI = "avi"
    M4V = "m4v"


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


class DiarizationSegment(BaseModel):
    """One speaker turn — output of DiarizationAgent."""
    speaker: str          # "Speaker 1", "Speaker 2", ...
    text: str
    start: float
    end: float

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

    # ── NLP Analysis Fields (added by new agents) ────────────────────
    refined_text: Optional[str] = None          # RefinementAgent output
    summary: Optional[str] = None               # SummaryAgent output
    sentiment: Optional[str] = None             # SentimentAgent: Positive/Negative/Neutral
    sentiment_score: Optional[float] = None     # FinBERT confidence 0.0–1.0
    flagged_for_review: bool = False            # True if confidence < 60%
    speaker_transcript: Optional[List[DiarizationSegment]] = None  # DiarizationAgent output

    # ── Sales Intelligence Fields (SalesIntelligenceAgent) ────────────────
    lead_stage:       Optional[str] = None      # Suspect / T0 / T1 / T2 / T3 / T4 Won / T4 Loss
    sales_intent:     Optional[str] = None      # High / Medium / Low
    sales_objections: Optional[str] = None      # JSON string: ["obj1", "obj2"]
    next_action:      Optional[str] = None      # Recommended next step
    stage_reason:     Optional[str] = None      # Why this stage was assigned

    # ── CRM Fields (SalesIntelligenceAgent) ────────────────────────────
    customer_company:    Optional[str] = None   # Customer/prospect company name
    receiver_name:       Optional[str] = None   # Customer contact person name (who answered)
    caller_name:         Optional[str] = None   # Sales rep name (who made the call)
    customer_pain_points: Optional[str] = None  # JSON string: ["pain1", "pain2"]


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


class OpportunityStatus(str, Enum):
    PROSPECT    = "prospect"
    ACTIVE      = "active"
    PITCHED     = "pitched"
    CLOSED_WON  = "closed_won"
    CLOSED_LOST = "closed_lost"


class CustomerType(str, Enum):
    NEW      = "new"
    EXISTING = "existing"
    UNKNOWN  = "unknown"


class ContactCreate(BaseModel):
    phone_number:  str
    company_name:  str = ""
    contact_name:  str = ""
    email:         str = ""
    customer_type: CustomerType = CustomerType.NEW
    assigned_rep:  str = ""
    notes:         str = ""


class ContactOpportunityUpdate(BaseModel):
    opportunity_id: int
    status:         OpportunityStatus = OpportunityStatus.PROSPECT
    notes:          str = ""


class IntentCategory(str, Enum):
    BROCHURE = "brochure"
    DEMO     = "demo"
    MEETING  = "meeting"
    PRICING  = "pricing"
    GENERAL  = "general"


HUMAN_REQUIRED_INTENTS = {
    IntentCategory.BROCHURE,
    IntentCategory.DEMO,
    IntentCategory.MEETING,
    IntentCategory.PRICING,
}


class TranscriptionListItem(BaseModel):
    id: int
    filename: str
    duration: float
    language: str
    avg_confidence: float
    created_at: str
    status: str
    sentiment: Optional[str] = None
    sentiment_score: Optional[float] = None
    flagged_for_review: bool = False
    summary: Optional[str] = None
    speaker_count: Optional[int] = None
    lead_stage: Optional[str] = None
    sales_intent: Optional[str] = None
    customer_company: Optional[str] = None
    receiver_name: Optional[str] = None
    caller_name: Optional[str] = None
