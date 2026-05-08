# 🎙️ TranscriptAI

<div align="center">

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Whisper](https://img.shields.io/badge/Faster--Whisper-1.1.1-FF6F00?style=for-the-badge&logo=openai&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-aiosqlite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

**A production-grade, multi-agent Audio-to-Text transcription system powered by Faster-Whisper.**  
Supports file uploads, microphone recording, and real-time live transcription via WebSockets —  
all running locally on CPU with no GPU required.

[Features](#-features) • [Tech Stack](#-tech-stack) • [Architecture](#-architecture) • [Setup](#-setup) • [Usage](#-usage) • [API](#-api-reference)

</div>

---

## ✨ Features

### 🔴 Live Transcription (Real-Time)
- **Two-tier model strategy** for speed + quality on CPU:
  - `tiny` model (~39 MB) during recording — results appear in **< 1 second per chunk**
  - `distil-large-v3` model after stop — **full high-quality final transcript** from complete audio
- WebSocket-based streaming with chunked audio pipeline
- Live waveform visualizer while recording
- "Finalizing..." state shows high-quality result after session ends

### 🎤 Microphone Recording
- Record directly from browser microphone
- Automatic WebM → WAV conversion via FFmpeg
- Full pipeline: Ingestion → Preprocessing → Transcription → Validation → Storage

### 📁 File Upload Transcription
- Supports **MP3, WAV, M4A, AAC, FLAC, OGG, WMA, OPUS**
- Drag-and-drop upload interface
- Real-time pipeline progress tracking via WebSocket

### 🤖 Multi-Agent Pipeline
- **IngestionAgent** — file validation, format detection
- **PreprocessorAgent** — noise reduction, silence removal, audio normalization, resampling
- **TranscriptionAgent** — Faster-Whisper inference with configurable beam size and language
- **ValidationAgent** — confidence scoring, segment quality checks, repetition detection
- **StorageAgent** — SQLite persistence + JSON export

### 📊 History & Export
- View all past transcriptions with confidence scores
- Download as **TXT**, **SRT** (subtitles), or **JSON**
- Per-segment timestamps and confidence displayed

### ⚙️ Additional
- Multi-language support (English, Spanish, French, German, Hindi, Arabic, Chinese, Japanese, and more)
- Auto-language detection
- Dark mode UI with smooth animations
- Fully local — **no API keys, no cloud, no data leaves your machine**

---

## 🛠️ Tech Stack

### Backend
| Technology | Version | Purpose |
|---|---|---|
| **Python** | 3.11+ | Core runtime |
| **FastAPI** | 0.115.6 | REST API + WebSocket server |
| **Uvicorn** | 0.34.0 | ASGI server with hot reload |
| **Faster-Whisper** | 1.1.1 | CTranslate2-optimized Whisper inference |
| **CTranslate2** | 4.7.1 | INT8 quantized model execution |
| **aiosqlite** | 0.20.0 | Async SQLite database |
| **Librosa** | 0.10.2 | Audio loading and resampling |
| **NoiseReduce** | 3.0.3 | Spectral noise reduction |
| **SciPy** | 1.14.1 | Audio signal processing |
| **Pydantic** | 2.10.3 | Data validation and settings |
| **Loguru** | 0.7.3 | Structured logging |
| **python-dotenv** | 1.0.1 | Environment configuration |

### Frontend
| Technology | Purpose |
|---|---|
| **Vanilla HTML/CSS/JS** | Zero-dependency frontend |
| **WebSocket API** | Real-time live transcription streaming |
| **MediaRecorder API** | Browser-native audio capture |
| **Web Audio API** | Live waveform visualization |
| **DM Sans** (Google Fonts) | Modern typography |

### External Dependencies
| Tool | Purpose |
|---|---|
| **FFmpeg** | Audio format conversion (WebM → WAV) |
| **Faster-Whisper Models** | Auto-downloaded from HuggingFace Hub |

---

## 🏗️ Architecture

```
TranscriptAI/
├── main.py                     # FastAPI app entry point, lifespan, CORS
├── config/
│   └── settings.py             # Pydantic settings (reads .env)
├── app/
│   ├── agents/
│   │   ├── base_agent.py       # BaseAgent with retry logic & status logging
│   │   ├── orchestrator.py     # Pipeline coordinator (runs agents sequentially)
│   │   ├── ingestion_agent.py  # File ingestion & validation
│   │   ├── preprocessor_agent.py  # Noise reduction, resampling, normalization
│   │   ├── transcription_agent.py # Faster-Whisper inference (two model tiers)
│   │   ├── validation_agent.py    # Quality gating (confidence, segments)
│   │   └── storage_agent.py       # SQLite + JSON export
│   ├── api/
│   │   └── routes.py           # REST + WebSocket endpoints
│   ├── core/
│   │   └── models.py           # Pydantic models (PipelineState, TranscriptionResult)
│   ├── db/
│   │   └── database.py         # Async SQLite manager
│   ├── static/
│   │   ├── css/style.css       # Dark theme, animations, responsive layout
│   │   └── js/app.js           # Frontend logic, WebSocket handling
│   └── templates/
│       └── index.html          # Jinja2 HTML template
├── requirements.txt
├── .env.example
└── transcriptai.db             # Auto-created SQLite database
```

### Multi-Agent Pipeline Flow

```
Audio Input (file / mic / live stream)
        │
        ▼
┌─────────────────┐
│  IngestionAgent │  ← Validates format, reads metadata
└────────┬────────┘
         │
         ▼
┌──────────────────────┐
│  PreprocessorAgent   │  ← Resample → Noise reduce → Remove silence → Normalize
└──────────┬───────────┘
           │
           ▼
┌──────────────────────┐
│  TranscriptionAgent  │  ← Faster-Whisper (INT8) with VAD filter
└──────────┬───────────┘         Live: tiny model  |  Final/Upload: distil-large-v3
           │
           ▼
┌──────────────────────┐
│  ValidationAgent     │  ← Confidence check, segment integrity, repetition detection
└──────────┬───────────┘
           │
           ▼
┌──────────────────────┐
│  StorageAgent        │  ← SQLite + JSON export
└──────────────────────┘
```

### Live Transcription WebSocket Protocol

```
Browser ──────────────────────────────────────────► Server
  │  [binary] WebM/Opus audio chunk (every ~3s)       │
  │  [text]   {"type": "stop"}  ← when user stops      │
  │                                                     │
  ◄──────────────────────────────────────────────────── │
  │  {"type": "ready"}           ← model loaded         │
  │  {"type": "transcript", "text": "...", "quality": "live"}
  │  {"type": "processing", "message": "..."}           │
  │  {"type": "final", "text": "...", "segments": [...]}│
  │  {"type": "silence"}                                │
  │  {"type": "error", "message": "..."}                │
```

---

## ⚡ Performance (CPU-Only, Intel i5)

| Mode | Model | Latency | Accuracy |
|---|---|---|---|
| Live (per chunk) | `tiny` (INT8) | **~0.3–0.8s** | Good (preview) |
| Final burst | `distil-large-v3` (INT8) | ~5–15s/min audio | **Excellent** |
| File upload | `distil-large-v3` (INT8) | ~20–30s/min audio | **Excellent** |

> All models use `compute_type=int8` and `cpu_threads=os.cpu_count()` for maximum CPU utilization.

---

## 🚀 Setup

### Prerequisites
- Python 3.11+
- [FFmpeg](https://ffmpeg.org/download.html) installed and added to PATH
- ~3 GB disk space for models (auto-downloaded)

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/YOUR_USERNAME/TranscriptAI.git
cd TranscriptAI

# 2. Create virtual environment
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env if needed (default settings work out of the box)

# 5. Run the server
python main.py
```

Open **http://localhost:8004** in your browser.

> **First run**: Models download automatically from HuggingFace (~750 MB for distil-large-v3, ~75 MB for tiny). Subsequent starts use the cached models.

### FFmpeg Setup (Windows)

```powershell
# Option A: winget
winget install Gyan.FFmpeg

# Option B: manual
# Download from https://ffmpeg.org/download.html
# Extract to C:\ffmpeg\
# Add C:\ffmpeg\bin to System PATH
```

---

## 🎛️ Configuration

All settings are in `.env`:

```env
# App
APP_NAME=TranscriptAI
APP_VERSION=1.0.0
API_PORT=8004

# Whisper Model
WHISPER_MODEL_SIZE=distil-large-v3   # or: tiny, base, small, medium, large-v3
WHISPER_DEVICE=cpu
WHISPER_COMPUTE_TYPE=int8
WHISPER_LANGUAGE=en                  # or: auto (for auto-detection)
WHISPER_BEAM_SIZE=5

# Validation
MIN_CONFIDENCE_SCORE=0.7             # Hard-fail only below 0.4; 0.4-0.7 is a warning
MAX_RETRY_ATTEMPTS=3

# Upload
MAX_UPLOAD_SIZE_MB=500
```

---

## 📡 API Reference

### REST Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/transcribe/upload` | Upload audio file for transcription |
| `POST` | `/api/transcribe/microphone` | Transcribe microphone WebM recording |
| `GET` | `/api/transcriptions` | List all transcriptions |
| `GET` | `/api/transcriptions/{id}` | Get transcription with segments |
| `DELETE` | `/api/transcriptions/{id}` | Delete a transcription |
| `GET` | `/api/transcriptions/{id}/download?format=txt\|srt\|json` | Download transcript |
| `GET` | `/api/job/{job_id}` | Get pipeline job status |
| `GET` | `/api/formats` | List supported audio formats |

### WebSocket Endpoints

| Endpoint | Description |
|---|---|
| `WS /api/ws/live-transcribe` | Real-time live transcription stream |
| `WS /api/ws/{job_id}` | Pipeline progress updates |

---

## 🗺️ Roadmap

- [ ] Speaker diarization (who said what)
- [ ] Batch file processing
- [ ] REST API authentication
- [ ] Docker containerization
- [ ] GPU (CUDA) support
- [ ] Export to Word/PDF
- [ ] Webhook notifications on completion

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

<div align="center">
Built with ❤️ using FastAPI + Faster-Whisper
</div>
