"""FastAPI API routes for TranscriptAI."""

import os
import json
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, UploadFile, File, Form, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import JSONResponse, FileResponse
from loguru import logger

from app.agents.orchestrator import orchestrator
from app.db.database import db_manager
from app.core.auth import (
    hash_password, verify_password, create_token,
    get_current_user, require_manager, require_admin,
)
from config.settings import settings

router = APIRouter(prefix="/api", tags=["transcription"])

# Track WebSocket connections for progress updates
active_connections: dict[str, WebSocket] = {}

# BCI own names — strip from customer_company when generating emails
_BCI_OWN_NAMES = frozenset({
    "blue chip informatics", "blue chip informatics pvt. ltd.",
    "blue chip informatics pvt ltd", "blue chip informatics private limited",
    "bluechip informatics", "blue chip", "bci",
})


@router.post("/transcribe/upload")
async def transcribe_upload(
    file: UploadFile = File(...),
    language: str = Form(default="en")
):
    """Upload an audio file for transcription."""
    # Validate file extension — accepts both audio and video formats
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in settings.all_supported_formats_list:
        return JSONResponse(
            status_code=400,
            content={
                "error": f"Unsupported format: .{ext}",
                "supported": settings.all_supported_formats_list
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
            "id":               result.id,
            "filename":         result.filename,
            "language":         result.language,
            "duration":         result.duration,
            "full_text":        result.full_text,
            "refined_text":     result.refined_text,
            "summary":          result.summary,
            "sentiment":        result.sentiment,
            "sentiment_score":  result.sentiment_score,
            "flagged_for_review": result.flagged_for_review,
            "speaker_transcript": [
                {"speaker": s.speaker, "text": s.text,
                 "start": s.start, "end": s.end}
                for s in (result.speaker_transcript or [])
            ],
            # ── Sales Intelligence ──
            "lead_stage":       result.lead_stage,
            "sales_intent":     result.sales_intent,
            "sales_objections": result.sales_objections,
            "next_action":      result.next_action,
            "stage_reason":     result.stage_reason,
            # ── CRM ──
            "customer_company":    result.customer_company,
            "receiver_name":       result.receiver_name,
            "caller_name":         result.caller_name,
            "customer_pain_points": result.customer_pain_points,
            # ── Metadata ──
            "avg_confidence":   result.avg_confidence,
            "processing_time":  result.processing_time,
            "segments_count":   len(result.segments),
            "segments": [
                {
                    "id":         s.id,
                    "start":      s.start,
                    "end":        s.end,
                    "text":       s.text,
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
            "filename":         result.filename,
            "full_text":        result.full_text,
            "refined_text":     result.refined_text,
            "summary":          result.summary,
            "sentiment":        result.sentiment,
            "sentiment_score":  result.sentiment_score,
            "flagged_for_review": result.flagged_for_review,
            "duration":         result.duration,
            "avg_confidence":   result.avg_confidence,
            "processing_time":  result.processing_time,
            "speaker_transcript": [
                {"speaker": s.speaker, "text": s.text,
                 "start": s.start, "end": s.end}
                for s in (result.speaker_transcript or [])
            ],
            # ── Sales Intelligence ──
            "lead_stage":       result.lead_stage,
            "sales_intent":     result.sales_intent,
            "sales_objections": result.sales_objections,
            "next_action":      result.next_action,
            "stage_reason":     result.stage_reason,
            "segments": [
                {
                    "id":         s.id,
                    "start":      s.start,
                    "end":        s.end,
                    "text":       s.text,
                    "confidence": s.confidence
                }
                for s in result.segments
            ]
        }
    }


@router.get("/analytics")
async def get_analytics():
    """Aggregate sales intelligence data for the Analytics Dashboard."""
    data = await db_manager.get_analytics()
    return data


@router.get("/followups")
async def get_followups():
    """Get all pending follow-up actions for the Follow-up Tracker."""
    items = await db_manager.get_followups()
    return {"followups": items}


@router.post("/generate-email")
async def generate_email(request: Request):
    """Auto-generate a professional branded follow-up email using the LLM."""
    import asyncio
    body = await request.json()
    company     = body.get("customer_company", "") or ""
    # Don't let our own company name appear as the customer
    if company.strip().lower() in _BCI_OWN_NAMES:
        company = ""
    receiver    = body.get("receiver_name", "")
    caller_name = body.get("caller_name", "")
    pain_points = body.get("pain_points", [])
    objections  = body.get("objections", [])
    next_action = body.get("next_action", "")
    summary     = body.get("summary", "")
    stage       = body.get("lead_stage", "T0")

    # Determine if this is a follow-up or general email
    has_followup = bool(next_action and next_action.strip()
                        and stage not in ("T4 Won", "T4 Loss"))

    if has_followup:
        prompt = f"""You are a senior business development representative at Blue Chip Informatics Private Limited, a specialist ERP consulting firm. Write a formal, persuasive follow-up email to a prospective client after a sales call.

Context:
- Customer Company: {company or 'their company'}
- Recipient Name: {receiver or 'the team'}
- Call Summary: {summary}
- Pain Points Identified: {', '.join(pain_points) if pain_points else 'Not specified'}
- Objections Raised: {', '.join(objections) if objections else 'None'}
- Agreed Next Step: {next_action}
- Current Lead Stage: {stage}

Writing standards:
- 130–160 words
- Tone: formal, consultative, and confident — not generic or pushy
- Open with a direct, specific reference to the call (avoid "hope this finds you well", "as per our conversation", "circling back", "touching base")
- Articulate clear value aligned to their identified pain points
- One precise call-to-action reflecting the agreed next step
- Address the recipient as "Dear {receiver or 'there'},"
- Do NOT include a subject line
- End with "Warm regards," only — no name, no position, no placeholders, no brackets like [Your Name]
- Do NOT fabricate any details not present in the context above

Write the email:"""
    else:
        prompt = f"""You are a senior business development representative at Blue Chip Informatics Private Limited, a specialist ERP consulting firm. Write a gracious, professional thank-you email to a business contact following a call.

Context:
- Customer Company: {company or 'their company'}
- Recipient Name: {receiver or 'the team'}
- Call Summary: {summary or 'A brief introductory call was held.'}
- Current Stage: {stage}

Writing standards:
- 100–130 words
- Tone: warm, professional, and appreciative — no sales pressure or urgency
- Acknowledge the conversation with genuine appreciation
- If the call summary mentions specific topics, reference them briefly
- Offer continued availability and support
- Address the recipient as "Dear {receiver or 'there'},"
- Do NOT include a subject line
- End with "Warm regards," only — no placeholders, no brackets
- Do NOT fabricate any details not present in the context above

Write the email:"""


    def _generate():
        from app.agents.gguf_loader import is_gguf_available, gguf_chat
        if is_gguf_available():
            try:
                return gguf_chat(
                    "You are a professional sales email writer. Write concise, personalized follow-up emails.",
                    prompt, max_tokens=300, temperature=0.2
                )
            except Exception as e:
                return f"Error: {e}"

        from config.settings import settings
        if settings.openai_api_key and settings.openai_api_key.strip():
            try:
                from openai import OpenAI
                client = OpenAI(api_key=settings.openai_api_key.strip())
                resp = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are an expert B2B sales communication writer for an ERP consulting firm. Write formal, persuasive, and authentic emails that build trust with enterprise clients."},
                        {"role": "user",   "content": prompt},
                    ],
                    max_tokens=300, temperature=0.2,
                )
                return resp.choices[0].message.content.strip()
            except Exception as e:
                return f"Error: {e}"

        return "Email generation unavailable — no LLM configured."

    loop = asyncio.get_running_loop()
    email_text = await loop.run_in_executor(None, _generate)

    # Wrap plain text in professional branded HTML template
    from app.email_template import build_html_email
    email_html = build_html_email(
        body_text=email_text,
        recipient_name=receiver,
        customer_company=company,
        caller_name=caller_name,
        is_followup=has_followup,
    )

    return {"email": email_text, "email_html": email_html}


@router.post("/send-email")
async def send_email(request: Request):
    """Send a generated email via Microsoft Graph (Office 365) and track it for auto-reply."""
    body             = await request.json()
    to_address       = (body.get("to_address")     or "").strip()
    subject          = (body.get("subject")         or "Follow-up from Blue Chip Informatics").strip()
    html_body        = body.get("email_html", "")
    recipient_name   = (body.get("recipient_name")  or "").strip()
    transcription_id = body.get("transcription_id")
    context          = body.get("context") or {}   # {customer_company, caller_name, pain_points}

    if not to_address:
        return JSONResponse(status_code=400, content={"error": "Recipient email address is required."})
    if not html_body:
        return JSONResponse(status_code=400, content={"error": "Email HTML is required."})
    if not (settings.graph_client_id and settings.graph_client_secret and settings.graph_tenant_id):
        return JSONResponse(
            status_code=503,
            content={"error": "Email sending is not configured. Add GRAPH_CLIENT_ID / GRAPH_CLIENT_SECRET / GRAPH_TENANT_ID to .env."}
        )

    from app.email_sender import send_email_via_graph
    result = await send_email_via_graph(
        to_address    = to_address,
        subject       = subject,
        html_body     = html_body,
        sender_email  = settings.graph_user_email,
        client_id     = settings.graph_client_id,
        client_secret = settings.graph_client_secret,
        tenant_id     = settings.graph_tenant_id,
    )
    if result.get("success"):
        # Track for auto-reply monitoring
        try:
            await db_manager.save_sent_email(
                recipient_email  = to_address,
                subject          = subject,
                conversation_id  = result.get("conversation_id", ""),
                graph_message_id = result.get("graph_message_id", ""),
                recipient_name   = recipient_name,
                transcription_id = transcription_id,
                context          = context,
            )
        except Exception as e:
            logger.warning(f"Could not track sent email: {e}")
        return {"message": result["message"]}
    return JSONResponse(status_code=500, content={"error": result.get("error", "Send failed.")})


@router.get("/sent-emails")
async def get_sent_emails():
    """Return all tracked sent emails with their auto-reply status."""
    emails = await db_manager.get_sent_emails()
    return {"sent_emails": emails}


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


# ── Authentication Endpoints ───────────────────────────────────────────────────

@router.post("/auth/login")
async def login(request: Request):
    """Authenticate user and return a JWT token."""
    body    = await request.json()
    email   = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    if not email or not password:
        return JSONResponse(status_code=400, content={"detail": "Email and password required."})

    user = await db_manager.get_user_by_email(email)
    if not user or not verify_password(password, user["password_hash"]):
        return JSONResponse(status_code=401, content={"detail": "Invalid email or password."})

    token = create_token(user["id"], user["email"], user["role"], user["name"])
    return {
        "token": token,
        "user": {
            "id":    user["id"],
            "name":  user["name"],
            "email": user["email"],
            "role":  user["role"],
        },
    }


@router.get("/auth/me")
async def me(current_user: dict = Depends(get_current_user)):
    """Return the currently authenticated user."""
    return current_user


@router.post("/auth/register")
async def register_user(request: Request, _: dict = Depends(require_admin)):
    """Create a new user. Admin only."""
    body     = await request.json()
    name     = (body.get("name") or "").strip()
    email    = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    role     = (body.get("role") or "rep").strip().lower()

    if not name or not email or not password:
        return JSONResponse(status_code=400, content={"detail": "name, email, and password are required."})
    if role not in ("admin", "manager", "rep"):
        return JSONResponse(status_code=400, content={"detail": "role must be admin, manager, or rep."})

    try:
        user_id = await db_manager.create_user(name, email, hash_password(password), role)
        return {"id": user_id, "name": name, "email": email, "role": role}
    except ValueError as e:
        return JSONResponse(status_code=409, content={"detail": str(e)})


@router.get("/auth/users")
async def list_users(_: dict = Depends(require_admin)):
    """List all users. Admin only."""
    users = await db_manager.list_users()
    for u in users:
        u.pop("password_hash", None)
    return {"users": users}


# ── Pipeline (Kanban) Endpoints ────────────────────────────────────────────────

@router.get("/pipeline")
async def get_pipeline(current_user: dict = Depends(get_current_user)):
    """Return all transcriptions grouped by lead_stage for the Kanban board."""
    pipeline = await db_manager.get_pipeline_by_stage()
    return {"pipeline": pipeline, "user": current_user}


@router.patch("/transcriptions/{transcription_id}/stage")
async def update_stage(
    transcription_id: int,
    request: Request,
    _: dict = Depends(get_current_user),
):
    """Update lead_stage of a transcription (Kanban drag-and-drop)."""
    body      = await request.json()
    new_stage = (body.get("stage") or "").strip()
    updated   = await db_manager.update_lead_stage(transcription_id, new_stage)
    if not updated:
        return JSONResponse(
            status_code=400,
            content={"error": f"Invalid stage '{new_stage}' or transcription not found."}
        )
    return {"id": transcription_id, "stage": new_stage}


# ── Opportunities Catalog ──────────────────────────────────────────────────────

@router.get("/opportunities")
async def list_opportunities(_: dict = Depends(get_current_user)):
    """Return BCI's full opportunity catalog."""
    opps = await db_manager.list_opportunities()
    return {"opportunities": opps}


# ── Excel / CSV Import ─────────────────────────────────────────────────────────

@router.post("/contacts/import-excel")
async def import_contacts_excel(
    file: UploadFile = File(...),
    _: dict = Depends(require_manager),
):
    """
    Import contacts from an Excel (.xlsx) or CSV file.

    Expected columns (case-insensitive, order doesn't matter):
      Phone Number | Company | Contact Name | Email | Type | Assigned Rep | Opportunity
    """
    try:
        import io
        content = await file.read()
        filename = (file.filename or "").lower()

        rows = []

        if filename.endswith(".csv"):
            import csv
            reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
            raw_rows = list(reader)
        elif filename.endswith((".xlsx", ".xls")):
            try:
                import openpyxl
                wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
                ws = wb.active
                headers = [str(c.value or "").strip().lower() for c in next(ws.rows)]
                raw_rows = []
                for row in ws.rows:
                    raw_rows.append({headers[i]: str(c.value or "").strip() for i, c in enumerate(row)})
                raw_rows = raw_rows[1:]  # skip header row
            except ImportError:
                return JSONResponse(
                    status_code=422,
                    content={"error": "openpyxl not installed. Run: pip install openpyxl"}
                )
        else:
            return JSONResponse(
                status_code=400,
                content={"error": "Only .xlsx, .xls, or .csv files are supported."}
            )

        # Normalize column names
        _COL_MAP = {
            "phone number": "phone_number", "phone": "phone_number",
            "mobile": "phone_number", "contact no": "phone_number",
            "company": "company_name", "company name": "company_name", "organisation": "company_name",
            "contact name": "contact_name", "name": "contact_name", "customer name": "contact_name",
            "email": "email", "email address": "email",
            "type": "customer_type", "customer type": "customer_type", "status": "customer_type",
            "assigned rep": "assigned_rep", "sales rep": "assigned_rep", "rep": "assigned_rep",
            "opportunity": "opportunity_name", "product": "opportunity_name", "service": "opportunity_name",
            "notes": "notes", "remarks": "notes",
        }

        for raw in raw_rows:
            normalized = {}
            for k, v in raw.items():
                mapped = _COL_MAP.get(k.lower().strip(), k.lower().strip())
                normalized[mapped] = v
            # Normalize customer_type value
            ctype = (normalized.get("customer_type") or "new").lower()
            normalized["customer_type"] = "existing" if ctype in ("existing", "yes", "1", "true") else "new"
            rows.append(normalized)

        if not rows:
            return JSONResponse(status_code=400, content={"error": "No data rows found in the file."})

        result = await db_manager.import_contacts_bulk(rows)
        return {
            "message": f"Import complete: {result['imported']} contacts imported, {result['errors']} errors.",
            **result
        }

    except Exception as e:
        logger.error(f"Excel import error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


# ── Client Identification (after transcription) ────────────────────────────────

@router.post("/contacts/identify")
async def identify_client(request: Request, _: dict = Depends(get_current_user)):
    """
    Given transcription data, identify if the caller is an existing client or new lead.
    Returns contact details, current opportunities, and upsell suggestion.
    """
    body         = await request.json()
    phone        = (body.get("phone_number") or "").strip()
    company      = (body.get("customer_company") or "").strip()
    summary      = body.get("summary") or ""
    filename     = (body.get("filename") or "").strip()

    from app.services.client_identifier import identify_contact
    result = await identify_contact(
        phone_number  = phone or None,
        company_name  = company or None,
        summary_text  = summary or None,
        db_manager    = db_manager,
        filename      = filename or None,
    )
    return result



@router.get("/contacts/{contact_id}/upsell")
async def get_contact_upsell(contact_id: int, _: dict = Depends(get_current_user)):
    """Return the best upsell opportunity for a given contact."""
    upsell = await db_manager.get_upsell_suggestion(contact_id)
    return {"contact_id": contact_id, "upsell": upsell}


@router.post("/contacts/{contact_id}/generate-email")
async def generate_contact_email(
    contact_id: int,
    request: Request,
    _: dict = Depends(get_current_user),
):
    """
    Generate a context-aware email for a contact:
    - Existing client → engagement email mentioning current products + upsell
    - New lead → introduction email
    """
    import asyncio
    body   = await request.json()
    detail = await db_manager.get_contact_detail(contact_id)
    if not detail:
        return JSONResponse(status_code=404, content={"error": "Contact not found."})

    is_existing  = detail.get("customer_type") == "existing"
    company      = detail.get("company_name") or body.get("customer_company") or ""
    receiver     = detail.get("contact_name") or body.get("receiver_name") or ""
    caller_name  = body.get("caller_name") or ""
    summary      = body.get("summary") or ""

    opp_names    = [o["name"] for o in (detail.get("opportunities") or [])]
    upsell       = await db_manager.get_upsell_suggestion(contact_id)

    if is_existing:
        current_products = ", ".join(opp_names) if opp_names else "existing BCI solutions"
        upsell_line      = f"Additionally, we believe {upsell} could bring significant value to your operations." if upsell else ""
        prompt = f"""You are a senior business development representative at Blue Chip Informatics Private Limited, a specialist ERP consulting firm.
Write a warm, relationship-focused engagement email to an existing client after a call.

Context:
- Client Company: {company or 'their company'}
- Recipient Name: {receiver or 'the team'}
- Current BCI Solutions They Use: {current_products}
- Call Summary: {summary or 'A follow-up call was conducted.'}
- Upsell Opportunity: {upsell or 'further optimisation of current solutions'}

Writing standards:
- 140–170 words
- Tone: warm, consultative, relationship-first — not salesy
- Reference their existing solutions naturally to show you know their business
- Mention the upsell opportunity as a natural progression, not a hard sell
- One clear call-to-action
- Address as "Dear {receiver or 'there'},"
- Do NOT include a subject line
- End with "Warm regards," only — no name, no placeholders
- Do NOT fabricate any details

Write the email:"""
    else:
        prompt = f"""You are a senior business development representative at Blue Chip Informatics Private Limited, a specialist ERP consulting firm.
Write a professional, introductory email to a new potential client after an initial call.

Context:
- Prospect Company: {company or 'their company'}
- Recipient Name: {receiver or 'the team'}
- Call Summary: {summary or 'An initial discovery call was conducted.'}
- BCI Solutions Relevant to Them: Infor SyteLine, Infor LN, Microsoft Dynamics 365, AI & Automation, Humanet HR

Writing standards:
- 130–160 words
- Tone: formal, welcoming, consultative — not generic
- Briefly introduce BCI's relevant ERP expertise aligned to what you heard in the call
- Include a soft but clear call-to-action (e.g., scheduling a discovery demo)
- Address as "Dear {receiver or 'there'},"
- Do NOT include a subject line
- End with "Warm regards," only — no placeholders
- Do NOT fabricate details

Write the email:"""

    def _generate():
        from app.agents.gguf_loader import is_gguf_available, gguf_chat
        if is_gguf_available():
            try:
                return gguf_chat("You are a professional sales email writer.", prompt, max_tokens=320, temperature=0.2)
            except Exception as e:
                return f"Error: {e}"
        from config.settings import settings
        if settings.openai_api_key and settings.openai_api_key.strip():
            try:
                from openai import OpenAI
                client = OpenAI(api_key=settings.openai_api_key.strip())
                resp = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are an expert B2B sales communication writer for an ERP consulting firm."},
                        {"role": "user", "content": prompt},
                    ],
                    max_tokens=320, temperature=0.2,
                )
                return resp.choices[0].message.content.strip()
            except Exception as e:
                return f"Error: {e}"
        return "Email generation unavailable — no LLM configured."

    loop = asyncio.get_running_loop()
    email_text = await loop.run_in_executor(None, _generate)

    from app.email_template import build_html_email
    email_html = build_html_email(
        body_text        = email_text,
        recipient_name   = receiver,
        customer_company = company,
        caller_name      = caller_name,
        is_followup      = is_existing,
    )

    return {
        "email":      email_text,
        "email_html": email_html,
        "is_existing": is_existing,
        "contact":    detail,
        "upsell":     upsell,
    }




# ── Contacts / Customer Intelligence ──────────────────────────────────────────

@router.get("/contacts/summary")
async def contacts_summary(_: dict = Depends(get_current_user)):
    """Return new/existing/total counts for the contacts header."""
    return await db_manager.get_contacts_summary()


@router.get("/contacts")
async def list_contacts(
    customer_type: Optional[str] = None,
    assigned_rep: Optional[str] = None,
    opportunity: Optional[str] = None,
    _: dict = Depends(get_current_user),
):
    """List all contacts with their linked opportunities. Supports filtering."""
    contacts = await db_manager.list_contacts(
        customer_type=customer_type,
        assigned_rep=assigned_rep,
        opportunity_name=opportunity,
    )
    return {"contacts": contacts}


@router.post("/contacts")
async def create_contact(request: Request, _: dict = Depends(get_current_user)):
    """Manually create or update a contact record."""
    body = await request.json()
    phone = (body.get("phone_number") or "").strip()
    if not phone:
        return JSONResponse(status_code=400, content={"error": "phone_number is required."})
    contact_id = await db_manager.upsert_contact(
        phone_number=phone,
        company_name=body.get("company_name", ""),
        contact_name=body.get("contact_name", ""),
        email=body.get("email", ""),
        customer_type=body.get("customer_type", "new"),
        assigned_rep=body.get("assigned_rep", ""),
        notes=body.get("notes", ""),
    )
    return {"id": contact_id}


@router.get("/contacts/phone/{phone_number}")
async def lookup_by_phone(phone_number: str, _: dict = Depends(get_current_user)):
    """Look up a contact by phone number."""
    contact = await db_manager.get_contact_by_phone(phone_number)
    if not contact:
        return JSONResponse(status_code=404, content={"error": "Contact not found."})
    return contact


@router.get("/contacts/{contact_id}")
async def get_contact(contact_id: int, _: dict = Depends(get_current_user)):
    """Get full contact detail including linked opportunities and call history."""
    detail = await db_manager.get_contact_detail(contact_id)
    if not detail:
        return JSONResponse(status_code=404, content={"error": "Contact not found."})
    return detail


@router.post("/contacts/{contact_id}/opportunities")
async def link_opportunity(
    contact_id: int,
    request: Request,
    _: dict = Depends(get_current_user),
):
    """Link a BCI opportunity to a contact."""
    body           = await request.json()
    opportunity_id = body.get("opportunity_id")
    status         = body.get("status", "prospect")
    notes          = body.get("notes", "")
    if not opportunity_id:
        return JSONResponse(status_code=400, content={"error": "opportunity_id is required."})
    link_id = await db_manager.link_contact_opportunity(
        contact_id=contact_id,
        opportunity_id=opportunity_id,
        status=status,
        notes=notes,
    )
    return {"id": link_id, "contact_id": contact_id, "opportunity_id": opportunity_id}


# ── Inbox: Notifications ──────────────────────────────────────────────────────

@router.get("/notifications")
async def get_notifications(unread_only: bool = False, _: dict = Depends(get_current_user)):
    items = await db_manager.get_notifications(unread_only=unread_only)
    return {"notifications": items}


@router.get("/notifications/count")
async def notification_count(_: dict = Depends(get_current_user)):
    count = await db_manager.get_unread_notification_count()
    return {"unread": count}


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(notification_id: int, _: dict = Depends(get_current_user)):
    await db_manager.mark_notification_read(notification_id)
    return {"ok": True}


@router.post("/notifications/read-all")
async def mark_all_read(_: dict = Depends(get_current_user)):
    await db_manager.mark_all_notifications_read()
    return {"ok": True}


# ── Inbox: Reply Draft Queue ───────────────────────────────────────────────────

@router.get("/inbox/drafts")
async def list_drafts(_: dict = Depends(get_current_user)):
    """List all pending human-review drafts."""
    drafts = await db_manager.get_pending_drafts()
    return {"drafts": drafts}


@router.get("/inbox/drafts/{draft_id}")
async def get_draft(draft_id: int, _: dict = Depends(get_current_user)):
    """Return one draft with full conversation thread."""
    draft = await db_manager.get_draft(draft_id)
    if not draft:
        return JSONResponse(status_code=404, content={"error": "Draft not found."})
    return draft


@router.patch("/inbox/drafts/{draft_id}")
async def update_draft(draft_id: int, request: Request, _: dict = Depends(get_current_user)):
    """Update draft subject/body before sending."""
    body    = await request.json()
    subject = (body.get("draft_subject") or "").strip()
    text    = (body.get("draft_body")    or "").strip()
    if not text:
        return JSONResponse(status_code=400, content={"error": "draft_body is required."})
    updated = await db_manager.update_draft(draft_id, subject, text)
    if not updated:
        return JSONResponse(status_code=404, content={"error": "Draft not found."})
    return {"ok": True}


@router.post("/inbox/drafts/{draft_id}/attachment")
async def upload_draft_attachment(
    draft_id: int,
    file: UploadFile = File(...),
    _: dict = Depends(get_current_user),
):
    """Upload a PDF/doc to attach to a draft reply."""
    allowed_types = {
        "application/pdf", "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
    if file.content_type not in allowed_types:
        return JSONResponse(
            status_code=400,
            content={"error": f"Unsupported file type: {file.content_type}. Allowed: PDF, DOCX, PPTX."}
        )

    attach_dir = Path(__file__).parent.parent.parent / "uploads" / "attachments"
    attach_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"draft_{draft_id}_{file.filename}"
    file_path = attach_dir / safe_name
    content = await file.read()
    file_path.write_bytes(content)

    await db_manager.set_draft_attachment(draft_id, str(file_path), file.filename)
    return {"ok": True, "filename": file.filename, "size": len(content)}


@router.post("/inbox/drafts/{draft_id}/send")
async def send_draft(draft_id: int, _: dict = Depends(get_current_user)):
    """Send an approved (and optionally edited) draft reply, with optional file attachment."""
    draft = await db_manager.get_draft(draft_id)
    if not draft:
        return JSONResponse(status_code=404, content={"error": "Draft not found."})
    if draft["status"] != "pending_review":
        return JSONResponse(status_code=400, content={"error": f"Draft is already '{draft['status']}'."})
    if not draft.get("recipient_email"):
        return JSONResponse(status_code=400, content={"error": "No recipient email on this draft."})
    if not (settings.graph_client_id and settings.graph_client_secret and settings.graph_tenant_id):
        return JSONResponse(status_code=503, content={"error": "Graph API not configured."})

    from app.email_template import build_html_email
    email_html = build_html_email(
        body_text=draft["draft_body"],
        recipient_name=draft.get("recipient_name", ""),
        customer_company="",
        caller_name="Sales Team",
        is_followup=False,
        cta_text="Reply to this email",
        cta_url=f"mailto:{settings.graph_user_email}",
    )

    # Load attachment bytes if one was uploaded
    attachments = None
    att_path = draft.get("attachment_path", "")
    att_name = draft.get("attachment_name", "")
    if att_path and Path(att_path).exists():
        att_bytes = Path(att_path).read_bytes()
        import mimetypes
        mime, _ = mimetypes.guess_type(att_name)
        attachments = [{"name": att_name, "content_bytes": att_bytes,
                        "content_type": mime or "application/octet-stream"}]

    from app.email_sender import send_email_via_graph
    result = await send_email_via_graph(
        to_address    = draft["recipient_email"],
        subject       = draft["draft_subject"],
        html_body     = email_html,
        sender_email  = settings.graph_user_email,
        client_id     = settings.graph_client_id,
        client_secret = settings.graph_client_secret,
        tenant_id     = settings.graph_tenant_id,
        attachments   = attachments,
    )

    if not result.get("success"):
        return JSONResponse(status_code=500, content={"error": result.get("error", "Send failed.")})

    # Store outbound message in thread
    await db_manager.save_email_message(
        conversation_id  = draft["conversation_id"],
        direction        = "outbound",
        from_address     = settings.graph_user_email,
        from_name        = "Blue Chip Informatics",
        to_address       = draft["recipient_email"],
        subject          = draft["draft_subject"],
        body_text        = draft["draft_body"],
        graph_message_id = result.get("graph_message_id", ""),
        sent_email_id    = draft.get("sent_email_id"),
        contact_id       = draft.get("contact_id"),
        is_auto_reply    = 0,
        intent_category  = draft.get("intent_category", ""),
    )

    await db_manager.mark_draft_sent(draft_id, status="sent")

    await db_manager.create_notification(
        type=          "auto_sent",
        title=         f"Reply sent to {draft.get('recipient_name') or draft['recipient_email']}",
        message=       f"Manual reply sent for {draft.get('intent_category', '')} request.",
        conversation_id= draft["conversation_id"],
        contact_id=    draft.get("contact_id"),
    )

    return {"ok": True, "message": f"Reply sent to {draft['recipient_email']}"}


@router.post("/inbox/drafts/{draft_id}/dismiss")
async def dismiss_draft(draft_id: int, _: dict = Depends(get_current_user)):
    """Dismiss a draft without sending."""
    ok = await db_manager.dismiss_draft(draft_id)
    if not ok:
        return JSONResponse(status_code=404, content={"error": "Draft not found."})
    return {"ok": True}


@router.get("/inbox/conversations")
async def list_all_conversations(_: dict = Depends(get_current_user)):
    """Return all email conversation summaries, most recent first."""
    threads = await db_manager.list_conversations()
    return {"conversations": threads, "total": len(threads)}


@router.get("/inbox/thread/{conversation_id}")
async def get_thread(conversation_id: str, _: dict = Depends(get_current_user)):
    """Return the full email thread for a conversation."""
    messages = await db_manager.get_conversation_messages(conversation_id)
    return {"conversation_id": conversation_id, "messages": messages}


@router.get("/inbox/attachment/{draft_id}")
async def download_attachment(draft_id: int, _: dict = Depends(get_current_user)):
    """Download the attachment file for a draft (for preview before sending)."""
    draft = await db_manager.get_draft(draft_id)
    if not draft or not draft.get("attachment_path"):
        return JSONResponse(status_code=404, content={"error": "No attachment found."})
    att_path = Path(draft["attachment_path"])
    if not att_path.exists():
        return JSONResponse(status_code=404, content={"error": "File not found on server."})
    return FileResponse(str(att_path), filename=draft.get("attachment_name", att_path.name))


# ── Contacts (continued) ───────────────────────────────────────────────────────

@router.patch("/contacts/{contact_id}/opportunities/{opportunity_id}")
async def update_opportunity_status(
    contact_id: int,
    opportunity_id: int,
    request: Request,
    _: dict = Depends(get_current_user),
):
    """Update the status of a contact's linked opportunity."""
    body   = await request.json()
    status = (body.get("status") or "").strip()
    updated = await db_manager.update_contact_opportunity_status(
        contact_id, opportunity_id, status
    )
    if not updated:
        return JSONResponse(
            status_code=400,
            content={"error": f"Invalid status '{status}' or link not found."}
        )
    return {"contact_id": contact_id, "opportunity_id": opportunity_id, "status": status}
