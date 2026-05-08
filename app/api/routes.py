"""FastAPI API routes for TranscriptAI."""

import os
import json
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, FileResponse
from loguru import logger

from app.agents.orchestrator import orchestrator
from app.db.database import db_manager
from config.settings import settings

router = APIRouter(prefix="/api", tags=["transcription"])

# Track WebSocket connections for progress updates
active_connections: dict[str, WebSocket] = {}


@router.post("/transcribe/upload")
async def transcribe_upload(
    file: UploadFile = File(...),
    language: str = Form(default="en")
):
    """Upload an audio file for transcription."""
    # Validate file extension
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in settings.supported_formats_list:
        return JSONResponse(
            status_code=400,
            content={
                "error": f"Unsupported format: .{ext}",
                "supported": settings.supported_formats_list
            }
        )

    # Save uploaded file
    upload_dir = Path("uploads")
    upload_dir.mkdir(exist_ok=True)
    file_path = upload_dir / file.filename

    with open(file_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # Run pipeline
    input_data = {
        "file_path": str(file_path),
        "filename": file.filename,
    }

    async def progress_cb(job_id, progress, message):
        ws = active_connections.get(job_id)
        if ws:
            try:
                await ws.send_json({
                    "job_id": job_id,
                    "progress": progress,
                    "message": message
                })
            except Exception:
                pass

    state = await orchestrator.run_pipeline(input_data, progress_cb)

    if state.status.value == "failed":
        return JSONResponse(
            status_code=500,
            content={"error": state.error, "job_id": state.job_id}
        )

    result = state.result
    return {
        "job_id": state.job_id,
        "status": "completed",
        "transcription": {
            "id": result.id,
            "filename": result.filename,
            "language": result.language,
            "duration": result.duration,
            "full_text": result.full_text,
            "avg_confidence": result.avg_confidence,
            "processing_time": result.processing_time,
            "segments_count": len(result.segments),
            "segments": [
                {
                    "id": s.id,
                    "start": s.start,
                    "end": s.end,
                    "text": s.text,
                    "confidence": s.confidence
                }
                for s in result.segments
            ]
        }
    }


@router.post("/transcribe/microphone")
async def transcribe_microphone(
    file: UploadFile = File(...),
    language: str = Form(default="en")
):
    """Transcribe a microphone recording (sent as WebM blob from browser)."""
    import subprocess
    import shutil

    upload_dir = Path("uploads")
    upload_dir.mkdir(exist_ok=True)

    uid = os.urandom(4).hex()

    # Browser sends WebM/Opus — save with correct extension first
    webm_path = upload_dir / f"mic_recording_{uid}.webm"
    with open(webm_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # Find ffmpeg — check PATH first, then known install location
    ffmpeg_exe = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
    if not Path(ffmpeg_exe).exists():
        webm_path.unlink(missing_ok=True)
        return JSONResponse(
            status_code=500,
            content={"error": "FFmpeg not found. Please install FFmpeg and add it to PATH."}
        )

    # Convert WebM → WAV using ffmpeg directly (bypasses pydub PATH issues)
    wav_filename = f"mic_recording_{uid}.wav"
    wav_path = upload_dir / wav_filename
    try:
        result = subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-i", str(webm_path),
                "-ac", "1",           # mono
                "-ar", "16000",       # 16kHz sample rate
                "-acodec", "pcm_s16le",  # 16-bit PCM WAV
                str(wav_path)
            ],
            capture_output=True, text=True, timeout=30
        )
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg error: {result.stderr[:200]}")
        logger.info(f"Converted mic recording: {webm_path.name} → {wav_filename}")
    except Exception as e:
        logger.error(f"WebM→WAV conversion failed: {e}")
        webm_path.unlink(missing_ok=True)
        wav_path.unlink(missing_ok=True)
        return JSONResponse(
            status_code=500,
            content={"error": f"Audio conversion failed: {str(e)}"}
        )

    # Clean up the webm file (best-effort, ignore if locked)
    try:
        webm_path.unlink(missing_ok=True)
    except PermissionError:
        pass

    input_data = {
        "file_path": str(wav_path),
        "filename": wav_filename,
    }

    state = await orchestrator.run_pipeline(input_data)

    if state.status.value == "failed":
        return JSONResponse(
            status_code=500,
            content={"error": state.error, "job_id": state.job_id}
        )

    result = state.result
    return {
        "job_id": state.job_id,
        "status": "completed",
        "transcription": {
            "filename": result.filename,
            "full_text": result.full_text,
            "duration": result.duration,
            "avg_confidence": result.avg_confidence,
            "processing_time": result.processing_time,
            "segments": [
                {
                    "id": s.id, "start": s.start, "end": s.end,
                    "text": s.text, "confidence": s.confidence
                }
                for s in result.segments
            ]
        }
    }


@router.get("/transcriptions")
async def list_transcriptions():
    """List all saved transcriptions."""
    items = await db_manager.list_transcriptions()
    return {"transcriptions": [item.model_dump() for item in items]}


@router.get("/transcriptions/{transcription_id}")
async def get_transcription(transcription_id: int):
    """Get a specific transcription with segments."""
    data = await db_manager.get_transcription(transcription_id)
    if not data:
        return JSONResponse(status_code=404, content={"error": "Not found"})
    return data


@router.delete("/transcriptions/{transcription_id}")
async def delete_transcription(transcription_id: int):
    """Delete a transcription."""
    deleted = await db_manager.delete_transcription(transcription_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "Not found"})
    return {"message": "Deleted successfully"}


@router.get("/transcriptions/{transcription_id}/download")
async def download_transcription(transcription_id: int, format: str = "txt"):
    """Download transcription as TXT, SRT, or JSON."""
    data = await db_manager.get_transcription(transcription_id)
    if not data:
        return JSONResponse(status_code=404, content={"error": "Not found"})

    filename_base = Path(data["filename"]).stem

    if format == "json":
        json_path = settings.export_path / f"transcription_{transcription_id}.json"
        if json_path.exists():
            return FileResponse(
                str(json_path),
                media_type="application/json",
                filename=f"{filename_base}.json"
            )
        # Generate on-the-fly
        content = json.dumps(data, indent=2, default=str)
        tmp = tempfile.NamedTemporaryFile(
            delete=False, suffix=".json", mode="w"
        )
        tmp.write(content)
        tmp.close()
        return FileResponse(
            tmp.name,
            media_type="application/json",
            filename=f"{filename_base}.json"
        )

    elif format == "srt":
        srt_content = _generate_srt(data["segments"])
        tmp = tempfile.NamedTemporaryFile(
            delete=False, suffix=".srt", mode="w", encoding="utf-8"
        )
        tmp.write(srt_content)
        tmp.close()
        return FileResponse(
            tmp.name,
            media_type="text/plain",
            filename=f"{filename_base}.srt"
        )

    else:  # txt
        tmp = tempfile.NamedTemporaryFile(
            delete=False, suffix=".txt", mode="w", encoding="utf-8"
        )
        tmp.write(data["full_text"])
        tmp.close()
        return FileResponse(
            tmp.name,
            media_type="text/plain",
            filename=f"{filename_base}.txt"
        )


@router.get("/job/{job_id}")
async def get_job_status(job_id: str):
    """Get the status of a transcription job."""
    state = orchestrator.get_job(job_id)
    if not state:
        return JSONResponse(status_code=404, content={"error": "Job not found"})

    return {
        "job_id": state.job_id,
        "status": state.status.value,
        "progress": state.progress,
        "current_agent": state.current_agent,
        "error": state.error,
    }


@router.get("/formats")
async def supported_formats():
    """List supported audio formats."""
    return {
        "formats": settings.supported_formats_list,
        "max_size_mb": settings.max_upload_size_mb
    }


# NOTE: /ws/live-transcribe MUST come before /ws/{job_id} to avoid
# the catch-all {job_id} parameter matching "live-transcribe" as a job ID.
@router.websocket("/ws/live-transcribe")
async def live_transcribe(websocket: WebSocket):
    """WebSocket endpoint for real-time live transcription.

    Two-tier model strategy (optimised for i5 CPU, no GPU):
      - LIVE chunks  -> tiny model  (~0.3-0.5 s/chunk, stays real-time)
      - FINAL burst  -> large model (high quality, runs after user stops)

    Message protocol
    ----------------
    Browser -> Server:
      binary frame          WebM/Opus audio chunk  (every ~3 s)
      text {"type":"stop"}  User stopped; wants full high-quality transcript

    Server -> Browser:
      {"type":"ready"}                    Models loaded, start speaking
      {"type":"transcript","text":...,"quality":"live"}  Real-time preview
      {"type":"processing","message":...} Final transcription in progress
      {"type":"final","text":...,"segments":[...]}       Complete transcript
      {"type":"silence","chunk":N}        Chunk had no speech
      {"type":"error","message":...}      Something went wrong
    """
    await websocket.accept()
    logger.info("Live transcription WebSocket connected")

    upload_dir = Path("uploads/live")
    upload_dir.mkdir(parents=True, exist_ok=True)

    async def safe_send(payload: dict) -> bool:
        """Send JSON; returns False if the socket is already closed."""
        try:
            await websocket.send_json(payload)
            return True
        except (WebSocketDisconnect, RuntimeError):
            return False

    try:
        from app.agents.transcription_agent import get_live_model, get_model

        ffmpeg_exe = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
        loop = asyncio.get_running_loop()
        lang = settings.whisper_language if settings.whisper_language != "auto" else None

        # Load tiny live model (fast – stays below real-time latency on i5)
        live_model = await loop.run_in_executor(None, get_live_model)
        logger.info("Live WS: tiny model ready")

        if not await safe_send({"type": "ready", "message": "Model loaded — start speaking"}):
            return

        accumulated_webm = bytearray()   # grows as chunks arrive
        last_processed_sec = 0.0         # cursor: everything before here is emitted
        overlap_sec = 1.5                # context fed to Whisper before the cursor
        chunk_idx = 0

        while True:
            # Receive next message — binary (audio) OR text (control command)
            try:
                msg = await websocket.receive()
            except (WebSocketDisconnect, RuntimeError):
                logger.info("Live WS: client disconnected")
                break

            if msg["type"] == "websocket.disconnect":
                logger.info("Live WS: client disconnected")
                break

            # ── TEXT CONTROL MESSAGE ─────────────────────────────────────────
            if msg.get("text"):
                try:
                    cmd = json.loads(msg["text"])
                except (json.JSONDecodeError, Exception):
                    continue

                if cmd.get("type") != "stop":
                    continue

                # User stopped recording — run full audio through large model
                logger.info(
                    f"Live WS: stop received — {len(accumulated_webm):,} bytes accumulated"
                )

                if len(accumulated_webm) < 1000:
                    await safe_send({
                        "type": "final", "text": "", "segments": [],
                        "message": "No audio recorded"
                    })
                    break

                if not await safe_send({
                    "type": "processing",
                    "message": "Converting audio for final transcript..."
                }):
                    break

                uid = os.urandom(4).hex()
                full_webm = upload_dir / f"live_{uid}_full.webm"
                full_wav  = upload_dir / f"live_{uid}_full.wav"

                try:
                    full_webm.write_bytes(accumulated_webm)

                    def convert_full():
                        return subprocess.run(
                            [ffmpeg_exe, "-y", "-loglevel", "error",
                             "-i", str(full_webm),
                             "-ac", "1", "-ar", "16000",
                             "-acodec", "pcm_s16le", str(full_wav)],
                            capture_output=True, text=True, timeout=120
                        )

                    proc = await loop.run_in_executor(None, convert_full)

                    if proc.returncode != 0:
                        err = (proc.stderr.strip().splitlines()[-1]
                               if proc.stderr.strip() else "ffmpeg error")
                        await safe_send({
                            "type": "error",
                            "message": f"Final audio conversion failed: {err}"
                        })
                        break

                    if not await safe_send({
                        "type": "processing",
                        "message": "Running high-quality transcription — please wait..."
                    }):
                        break

                    # Large model (distil-large-v3) — already cached from prior use
                    large_model = await loop.run_in_executor(None, get_model)
                    wav_str = str(full_wav)

                    def do_final():
                        segs, info = large_model.transcribe(
                            wav_str,
                            beam_size=5,
                            language=lang,
                            vad_filter=True,
                            vad_parameters=dict(
                                min_silence_duration_ms=500,
                                speech_pad_ms=300
                            ),
                            condition_on_previous_text=True,
                            no_speech_threshold=0.6,
                            word_timestamps=False,
                        )
                        return list(segs), info

                    segments, info = await loop.run_in_executor(None, do_final)

                    full_text = " ".join(
                        s.text.strip() for s in segments if s.text.strip()
                    )
                    seg_list = [
                        {
                            "start": round(s.start, 2),
                            "end":   round(s.end, 2),
                            "text":  s.text.strip()
                        }
                        for s in segments
                    ]

                    logger.info(
                        f"Live WS: final — {len(segments)} segments, "
                        f"{len(full_text)} chars"
                    )

                    await safe_send({
                        "type":     "final",
                        "text":     full_text,
                        "segments": seg_list,
                        "language": info.language if info else "en",
                        "duration": round(segments[-1].end if segments else 0, 1),
                    })

                except Exception as e:
                    import traceback
                    logger.error(
                        f"Final transcription error: {e}\n{traceback.format_exc()}"
                    )
                    await safe_send({
                        "type":    "error",
                        "message": f"Final transcription failed: {str(e)[:200]}"
                    })
                finally:
                    for p in (full_webm, full_wav):
                        try:
                            p.unlink(missing_ok=True)
                        except Exception:
                            pass

                break  # session complete after final

            # ── BINARY AUDIO CHUNK ───────────────────────────────────────────
            if not msg.get("bytes"):
                continue

            chunk_idx += 1
            accumulated_webm.extend(msg["bytes"])

            uid = os.urandom(4).hex()
            webm_path = upload_dir / f"live_{uid}.webm"
            wav_path  = upload_dir / f"live_{uid}.wav"

            try:
                webm_path.write_bytes(accumulated_webm)

                slice_start = max(0.0, last_processed_sec - overlap_sec)

                def convert_chunk(ss=slice_start):
                    cmd = [ffmpeg_exe, "-y", "-loglevel", "error"]
                    if ss > 0.01:
                        cmd += ["-ss", f"{ss:.3f}"]
                    cmd += [
                        "-i", str(webm_path),
                        "-ac", "1", "-ar", "16000",
                        "-acodec", "pcm_s16le", str(wav_path)
                    ]
                    return subprocess.run(
                        cmd, capture_output=True, text=True, timeout=30
                    )

                proc = await loop.run_in_executor(None, convert_chunk)

                if proc.returncode != 0:
                    err = (proc.stderr.strip().splitlines()[-1]
                           if proc.stderr.strip() else "ffmpeg error")
                    logger.warning(f"Live chunk {chunk_idx} ffmpeg: {err}")
                    if not await safe_send({
                        "type": "error",
                        "message": f"Audio conversion failed: {err}"
                    }):
                        break
                    continue

                slice_duration = max(0.0, (wav_path.stat().st_size - 44) / 32000.0)
                absolute_end   = slice_start + slice_duration

                if slice_duration < 0.2:
                    if not await safe_send({"type": "silence", "chunk": chunk_idx}):
                        break
                    continue

                # Transcribe with TINY model — ~0.3-0.5 s per chunk on i5
                _ws = str(wav_path)
                _ss = slice_start
                _lp = last_processed_sec

                def do_live(ws=_ws, ss=_ss, lp=_lp):
                    segs, inf = live_model.transcribe(
                        ws,
                        beam_size=1,   # greedy decode — fastest possible
                        language=lang,
                        vad_filter=True,
                        vad_parameters=dict(
                            min_silence_duration_ms=300,
                            speech_pad_ms=200
                        ),
                        condition_on_previous_text=False,
                        no_speech_threshold=0.6,
                    )
                    all_s = list(segs)
                    new_s = [s for s in all_s if (ss + s.end) > lp]
                    return all_s, new_s, inf

                all_segs, new_segs, info = await loop.run_in_executor(None, do_live)
                last_processed_sec = absolute_end

                if new_segs:
                    text = " ".join(
                        s.text.strip() for s in new_segs if s.text.strip()
                    ).strip()
                    if text:
                        if not await safe_send({
                            "type":     "transcript",
                            "text":     text,
                            "chunk":    chunk_idx,
                            "quality":  "live",
                            "language": info.language if info else "en",
                        }):
                            break
                        continue

                if not await safe_send({"type": "silence", "chunk": chunk_idx}):
                    break

            except (WebSocketDisconnect, RuntimeError):
                logger.info("Live WS: client disconnected during chunk")
                break
            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                logger.error(f"Live chunk {chunk_idx} error: {type(e).__name__}: {e}\n{tb}")
                if not await safe_send({
                    "type":    "error",
                    "message": f"{type(e).__name__}: {str(e)[:180]}"
                }):
                    break
            finally:
                for p in (webm_path, wav_path):
                    try:
                        p.unlink(missing_ok=True)
                    except Exception:
                        pass

    except (WebSocketDisconnect, RuntimeError):
        logger.info("Live transcription WebSocket disconnected")
    except Exception as e:
        logger.error(
            f"Live transcription WebSocket error: {type(e).__name__}: {e}"
        )
    finally:
        for f in upload_dir.glob("live_*"):
            try:
                f.unlink(missing_ok=True)
            except Exception:
                pass


@router.websocket("/ws/{job_id}")
async def websocket_progress(websocket: WebSocket, job_id: str):
    """WebSocket endpoint for real-time progress updates."""
    await websocket.accept()
    active_connections[job_id] = websocket
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        active_connections.pop(job_id, None)


def _generate_srt(segments: list) -> str:
    """Generate SRT subtitle format from segments."""
    lines = []
    for i, seg in enumerate(segments, 1):
        start = _format_srt_time(seg.get("start_time", seg.get("start", 0)))
        end = _format_srt_time(seg.get("end_time", seg.get("end", 0)))
        text = seg.get("text", "")
        lines.append(f"{i}")
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines)


def _format_srt_time(seconds: float) -> str:
    """Convert seconds to SRT time format: HH:MM:SS,mmm"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
