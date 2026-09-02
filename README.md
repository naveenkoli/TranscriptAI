# 🎙️ TranscriptAI — Multi-Agent Speech & Sales Intelligence System

<div align="center">

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Whisper](https://img.shields.io/badge/Faster--Whisper-1.1.1-FF6F00?style=for-the-badge&logo=openai&logoColor=white)
![LLM](https://img.shields.io/badge/GGUF-Mistral%20%7C%20Qwen-673AB7?style=for-the-badge)
![SQLite](https://img.shields.io/badge/SQLite-aiosqlite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

**A production-grade, multi-agent Audio-to-Text transcription, speaker diarization, sentiment analysis, CRM lead intelligence, and sales automation platform.**  
Runs 100% locally on CPU with zero mandatory external API dependencies, featuring live WebSocket streaming, local LLM reasoning (Mistral 7B / Qwen 14B), and automated email response workflows.

[Features](#-features) • [How to Use](#-how-to-use-step-by-step-guide) • [Architecture](#-architecture) • [Production Use Cases](#-production-use-cases) • [Quickstart & Launcher](#-quickstart--one-click-launch) • [Model Setup Guide](#-model-setup--download-guide) • [Pushing to GitHub](#-pushing-to-github) • [API Reference](#-api-reference)

</div>

---

## ✨ Overview & What It Is

**TranscriptAI** is an enterprise-ready, agentic AI platform designed to transform raw audio (sales calls, customer service recordings, board meetings, live dictations) into actionable structured intelligence and CRM insight. 

Unlike basic speech-to-text tools, TranscriptAI coordinates a **10-agent pipeline** that handles speech recognition, speaker separation (diarization), text cleanup, sentiment detection, executive summarization, sales framework scoring (**BAPO, BANT, MEDDPICC**), lead contact management, and automated email follow-up generation.

It is engineered specifically for **CPU efficiency** using INT8 quantization and CTranslate2, delivering low-latency real-time live transcription and deep offline LLM analytics without requiring expensive GPU infrastructure.

---

## 📖 How to Use (Step-by-Step Guide)

TranscriptAI provides an intuitive, modern web interface with specialized workspaces:

### 1. 📁 Upload File Workspace
- Drag-and-drop audio or video files into the upload zone (supports `MP3, WAV, M4A, AAC, FLAC, OGG, WMA, OPUS, MP4, MOV, MKV, WEBM, AVI`).
- **Live Pipeline Tracker**: Watch real-time progress across all 9 processing stages:
  `Ingestion` ➔ `Preprocessing` ➔ `Transcription` ➔ `Validation` ➔ `Refinement` ➔ `Summary` ➔ `Sentiment` ➔ `Speakers` ➔ `Storage`.
- Once completed, view full transcripts with timestamps, confidence scores, speaker turns, and executive key points.

### 2. 🎤 Microphone Recording Workspace
- Click **Start Recording** to capture audio directly from your browser microphone.
- Visual feedback via live Web Audio API visualizers.
- Stop recording to send the WebM audio automatically through the multi-agent pipeline.

### 3. 🔴 Live Real-Time Streaming Workspace
- Click the **Live** tab for instantaneous real-time dictation.
- **Two-tier speed strategy**:
  - `tiny` model (~39 MB) displays transcribed speech chunks on-screen in **< 0.8 seconds**.
  - `distil-large-v3` model (~750 MB) automatically re-transcribes the complete session when stopped for maximum final accuracy.

### 4. 📜 History & Export Workspace
- View all past transcripts with filtering, confidence scores, and sentiment badges (`Neutral`, `Positive`, `Negative`).
- Download transcripts in **TXT**, **SRT** (subtitles with exact timestamps), or **JSON** format.
- Click **View** to inspect full speaker turns, sales metrics, and AI summaries.

### 5. 👥 Contacts & CRM Management Workspace
- Manage company lead databases with metrics (**Total Contacts**, **New Leads**, **Existing Clients**).
- Import lead contact lists directly from CSV or Excel files.
- Filter contacts by Sales Representative, Opportunity Stage, or Account Type.
- View caller history and call records linked directly to individual contacts.

### 6. 📊 Analytics & Sales Intelligence Workspace
- Inspect call sentiment trends, speaker talk-time ratios, customer objection distribution, and framework scores (**BANT / MEDDPICC / BAPO**).

### 7. 📬 Inbox & Automated Follow-ups Workspace
- Review auto-generated customer email follow-up drafts created by the `CustomerReplyAgent`.
- Connect Microsoft Graph API (Office 365) to monitor incoming customer replies and dispatch automated follow-ups.

---

## 🚀 Features

### 🔴 Live WebSocket Transcription (Real-Time)
- **Two-tier model strategy** for instantaneous feedback + ultimate accuracy on CPU:
  - `tiny` model (~39 MB): Provides real-time preview results in **< 0.8 seconds per chunk** while recording.
  - `distil-large-v3` model (~750 MB): Runs a final burst re-transcription upon stopping for maximum accuracy.
- Browser-native live waveform visualization.

### 🎤 Microphone Recording & File Upload
- Supports all major audio/video formats: **MP3, WAV, M4A, AAC, FLAC, OGG, WMA, OPUS, MP4, MOV, MKV, WEBM, AVI**.
- Drag-and-drop file upload interface with progress tracking.
- Automated WebM to WAV normalization via FFmpeg.

### 👥 Speaker Diarization & Sentiment Tracking
- Integrates `pyannote.audio` to distinguish speaker turns ("Speaker 0", "Speaker 1").
- Identifies emotional tone and sentiment shifts across transcript segments (Positive, Neutral, Negative, Escalation risks).

### 🤖 Local LLM Reasoning & Refinement
- High-performance GGUF LLM execution using `llama-cpp-python`:
  - **Mistral-7B-Instruct-v0.3 Q4_K_M** (Fast & balanced)
  - **Qwen2.5-14B-Instruct Q4_K_M** (High precision)
- **Automatic Fallback Chain**: Local GGUF LLM → OpenAI GPT-4o-mini API → Local HuggingFace BART/T5 models.
- Contextual grammar synthesis and punctuation correction.

### 💼 Sales Intelligence & Auto-Reply
- Automatically extracts sales methodology frameworks: **BANT** (Budget, Authority, Need, Timeline), **MEDDPICC**, and **BAPO**.
- Detects customer pain points, budget constraints, decision criteria, and competitor mentions.
- Generates professional customer reply drafts and integrates with Microsoft Graph API (Office 365) for background email monitoring and auto-sending.

---

## 🏗️ Architecture

TranscriptAI operates via an **Agentic Orchestrator** that coordinates 10 autonomous, single-responsibility agents:

```
                          ┌──────────────────────────┐
                          │   Audio Input (File/Mic) │
                          └─────────────┬────────────┘
                                        │
                                        ▼
┌──────────────────────┐      ┌──────────────────┐
│    Email Monitor     ├─────►│  IngestionAgent  │  ← Format detection & metadata validation
└──────────────────────┘      └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │ PreprocessorAgent│  ← Noise reduction, silence removal, resampling
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │TranscriptionAgent│  ← Faster-Whisper INT8 (tiny / distil-large-v3)
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │ DiarizationAgent │  ← Speaker identification (pyannote)
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │ RefinementAgent  │  ← Grammar correction (GGUF / GPT / T5)
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │  SentimentAgent  │  ← Tone & emotion analysis
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │   SummaryAgent   │  ← Key takeaways & action items
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │ SalesIntel Agent │  ← BANT / MEDDPICC / BAPO scoring
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │ AutoReply Agent  │  ← Response drafting & email dispatch
                              └─────────┬────────┘
                                        │
                                        ▼
                              ┌──────────────────┐
                              │   StorageAgent   │  ← SQLite database + JSON export
                              └──────────────────┘
```

---

## 🏢 Production Use Cases

1. **Sales Call Intelligence & Deal Qualification**
   - Automatically analyze sales calls to verify if account executives covered budget, decision makers, and timelines (BANT / MEDDPICC).
   - Detect customer objections early and auto-generate personalized follow-up emails with quote attachments.

2. **CRM Lead Auto-Discovery & Pipeline Management**
   - Extract contact phone numbers, caller names, and company names directly from audio recordings.
   - Categorize contacts automatically into **New Leads** vs. **Existing Clients** and track deal progress across sales reps.

3. **Call Center Quality Assurance & Escalation Detection**
   - Transcribe customer service interactions with speaker diarization.
   - Flag dissatisfied customers based on sentiment shifts for immediate managerial review.

4. **Executive Meeting Summarization & Action Item Tracking**
   - Convert 1-hour board meetings or standups into structured Markdown summaries with clear action items and owner assignments.

5. **Local Medical & Legal Dictation**
   - Process confidential audio locally without transmitting sensitive patient or client data to external cloud providers.

---

## 🛠️ Tech Stack & Models

### Backend & Core
- **Framework**: FastAPI (Python 3.11+), Uvicorn, AsyncIO
- **Speech Engine**: Faster-Whisper (CTranslate2 INT8 quantization)
- **Local LLM Engine**: `llama-cpp-python` (GGUF quantization)
- **NLP Models**: Hugging Face Transformers (BART, T5, Pyannote)
- **Database**: Async SQLite (`aiosqlite`)
- **Signal Processing**: Librosa, SciPy, NoiseReduce, PyDub, FFmpeg

### Frontend
- **Interface**: Modern Dark-themed Vanilla HTML5 / CSS3 / JavaScript
- **Streaming**: WebSockets API for real-time audio chunk processing
- **Audio Capture**: Browser MediaRecorder API & Web Audio API visualizers

---

## 📦 Model Setup & Download Guide

To keep the GitHub repository lightweight, **no binary model files are committed to Git**. Large model files and model output folders are strictly ignored in `.gitignore`.

### Automatic Model Downloads (Zero Configuration)
When you start TranscriptAI for the first time:
- **Faster-Whisper Models** (`distil-large-v3`, `tiny`) automatically download from Hugging Face Hub on first use.
- **Local BART & T5 models** download automatically on demand if GGUF models are not installed.

### Optional: Pre-downloading Local GGUF LLM Models
For offline, high-precision summarization and sales analysis using **Mistral 7B** or **Qwen 2.5 14B**:

#### Windows (One-Click Helper)
Double-click `download_models.bat` in the project root folder.

#### Command Line (Cross-Platform)
```bash
# Activate virtual environment
source .venv/bin/activate  # Linux/macOS
.venv\Scripts\activate     # Windows

# Launch Interactive Downloader
python scripts/download_models.py
```

**Supported Local GGUF Models:**
- `Mistral-7B-Instruct-v0.3-Q4_K_M.gguf` (~4.4 GB) — *Recommended for 8GB–16GB RAM*
- `Qwen2.5-14B-Instruct-Q4_K_M` (~9.0 GB split files) — *Recommended for >16GB RAM*

Place GGUF models in either `./models/Mistral7b/` or `./models/qwen14b/`. The system automatically detects and selects the best available model.

---

## ⚡ Quickstart & One-Click Launch

### Prerequisites
1. **Python 3.11+** installed and added to PATH.
2. **FFmpeg** installed and added to PATH.
   - Windows installation: `winget install Gyan.FFmpeg`
   - Linux: `sudo apt install ffmpeg`
   - macOS: `brew install ffmpeg`

---

### Option A: Windows Batch Launcher (Recommended)
- **File Explorer**: Double-click **`run.bat`**
- **PowerShell**: Run **`.\run.bat`**
- **Command Prompt (CMD)**: Run **`run.bat`**

*(Note: Do NOT run `python run.bat` — `.bat` files are Windows batch scripts, not Python scripts!)*

`run.bat` automatically:
- Checks your Python environment.
- Creates `.venv` if missing.
- Installs dependencies from `requirements.txt`.
- Prepares default `.env` configuration.
- Creates required folders (`uploads`, `exports`, `logs`, `models`).
- Starts the FastAPI application at **http://localhost:8004**.

---

### Option B: Manual CLI Setup

```bash
# 1. Clone the repository
git clone https://github.com/YOUR_USERNAME/TranscriptAI.git
cd TranscriptAI

# 2. Create virtual environment
python -m venv .venv

# Activate virtual environment
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment configuration template
cp .env.example .env

# 5. Start application
python main.py
```

Navigate to **http://localhost:8004** in your browser.

---

## 🐙 Pushing to GitHub

Follow these simple steps to push TranscriptAI to your GitHub repository:

```bash
# 1. Check git status to ensure model files are safely ignored
git status

# 2. Add all project files
git add .

# 3. Commit your changes
git commit -m "Initial commit: TranscriptAI Multi-Agent Speech & Sales Intelligence System"

# 4. Add your GitHub remote repository (replace with your repository URL)
git remote add origin https://github.com/YOUR_USERNAME/TranscriptAI.git

# 5. Push to GitHub
git branch -M main
git push -u origin main
```

> **Note**: Heavy model files (`*.gguf`, `models/`, `Mistral7b/`, `qwen14b/`), databases (`*.db`), `.env` secrets, and runtime uploads are automatically ignored by [.gitignore](.gitignore) and will not be uploaded.

---

## 🎛️ Configuration Reference

All settings can be customized in `.env`:

```env
# Application Settings
APP_NAME=TranscriptAI
APP_VERSION=1.0.0
DEBUG=True
HOST=0.0.0.0
PORT=8004

# HuggingFace Token (Optional — required for pyannote speaker diarization)
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxxxxxx

# OpenAI API Key (Optional — fallback if GGUF model is not loaded)
OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxx

# Speech Recognition Settings
WHISPER_MODEL_SIZE=distil-large-v3    # Options: tiny, base, small, medium, distil-large-v3, large-v3
WHISPER_DEVICE=cpu                   # Options: cpu, cuda
WHISPER_COMPUTE_TYPE=int8            # Options: int8, float16, float32
WHISPER_LANGUAGE=en                  # Options: en, auto

# Audio Preprocessing
NOISE_REDUCTION_STRENGTH=0.75
SILENCE_THRESHOLD_DB=-40
MAX_UPLOAD_SIZE_MB=2000

# Microsoft Graph API (Optional — for background email monitoring & auto-send)
GRAPH_CLIENT_ID=
GRAPH_CLIENT_SECRET=
GRAPH_TENANT_ID=
GRAPH_USER_EMAIL=
```

---

## 📡 API Reference

### REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Web UI Dashboard |
| `GET` | `/health` | System health check |
| `POST` | `/api/transcribe/upload` | Upload audio/video file for full pipeline processing |
| `POST` | `/api/transcribe/microphone` | Transcribe recorded microphone WebM audio |
| `GET` | `/api/transcriptions` | Fetch transcription history |
| `GET` | `/api/transcriptions/{id}` | Get transcription details, segments, speaker turns & sales metrics |
| `DELETE` | `/api/transcriptions/{id}` | Delete a transcription entry |
| `GET` | `/api/transcriptions/{id}/download?format=txt\|srt\|json` | Download transcript in TXT, SRT, or JSON format |
| `GET` | `/api/job/{job_id}` | Get real-time status of an ongoing multi-agent job |

### WebSocket Endpoints

| Endpoint | Description |
|---|---|
| `WS /api/ws/live-transcribe` | Real-time audio chunk streaming & instant transcription |
| `WS /api/ws/{job_id}` | Live progress updates for async multi-agent jobs |

---

## 📁 Repository Directory Structure

```
TranscriptAI/
├── run.bat                     # Windows one-click application launcher
├── download_models.bat         # Windows launcher for GGUF model downloader
├── main.py                     # FastAPI application entry point & lifecycle
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variables template
├── .gitignore                  # Exclusion rules for models, databases & uploads
│
├── app/
│   ├── agents/                 # Multi-Agent implementation modules
│   │   ├── base_agent.py       # Base agent class with retry & logging
│   │   ├── orchestrator.py     # Master agent pipeline workflow coordinator
│   │   ├── ingestion_agent.py  # File validation & metadata extraction
│   │   ├── preprocessor_agent.py # Noise reduction & normalization
│   │   ├── transcription_agent.py # Faster-Whisper speech-to-text engine
│   │   ├── diarization_agent.py # Speaker turn separation (pyannote)
│   │   ├── refinement_agent.py # Contextual grammar cleanup
│   │   ├── sentiment_agent.py  # Sentiment & emotional tone analysis
│   │   ├── summary_agent.py    # Executive summary & key takeaway generator
│   │   ├── sales_intelligence_agent.py # BANT / MEDDPICC / BAPO analysis
│   │   ├── customer_reply_agent.py # Response drafting agent
│   │   ├── email_monitor.py    # Background email sync service
│   │   └── gguf_loader.py      # Unified local GGUF model loader singleton
│   │
│   ├── api/
│   │   └── routes.py           # REST endpoints & WebSocket handlers
│   ├── core/
│   │   └── models.py           # Pydantic data schemas & state models
│   ├── db/
│   │   └── database.py         # Async SQLite manager
│   ├── static/                 # Frontend CSS and JavaScript
│   └── templates/              # Jinja2 HTML templates
│
├── config/
│   └── settings.py             # Application settings & environment loader
│
└── scripts/
    └── download_models.py      # Interactive model downloading CLI script
```

---

## 📄 License

Distributed under the **MIT License**. See `LICENSE` for details.

---

<div align="center">
Built with ❤️ for High-Performance CPU-Optimized Speech & Sales Intelligence.
</div>
