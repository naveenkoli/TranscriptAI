"""TranscriptAI — Main FastAPI Application."""

import sys
import io
import os
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager

# ── Force UTF-8 everywhere on Windows ──────────────────────────────────────
# Prevents 'charmap' codec errors when GGUF/GPT output contains Unicode chars
os.environ.setdefault("PYTHONUTF8", "1")
if sys.stdout and hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "buffer"):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Must be set before any event loop is created.
# Windows SelectorEventLoop (default + reload mode) raises NotImplementedError
# when any code tries to use asyncio subprocesses (e.g. ctranslate2/faster-whisper).
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from config.settings import settings
from app.api.routes import router as api_router
from app.db.database import db_manager
from app.services.email_monitor import email_monitor


# Configure logging
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:HH:mm:ss}</green> | <level>{level:<7}</level> | "
           "<cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    level="DEBUG" if settings.debug else "INFO"
)
logger.add("logs/transcriptai.log", rotation="10 MB", retention="7 days")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown."""
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    Path("uploads").mkdir(exist_ok=True)
    Path("uploads/processed").mkdir(exist_ok=True)
    Path("exports").mkdir(exist_ok=True)
    Path("logs").mkdir(exist_ok=True)
    await db_manager.initialize()
    email_monitor.start()
    logger.info("All systems ready")
    yield
    email_monitor.stop()
    logger.info("Shutting down TranscriptAI")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Agentic AI Multi-Agent Audio-to-Text Transcription System",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files and templates
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# API routes
app.include_router(api_router)


# Frontend route
@app.get("/")
async def index(request: Request):
    return templates.TemplateResponse("index.html", {
        "request": request,
        "app_name": settings.app_name,
        "version": settings.app_version,
        "model_name": settings.whisper_model_size,
    })


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "app": settings.app_name,
        "version": settings.app_version
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        reload_excludes=[
            "models/*",
            "uploads/*",
            "logs/*",
            "exports/*",
            "data/*",
            "*.db",
            "*.log",
        ],
        loop="asyncio",
    )
