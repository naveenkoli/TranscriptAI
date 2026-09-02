"""Video utilities — extract audio tracks from video files using FFmpeg."""

import shutil
import subprocess
from pathlib import Path

from loguru import logger

from config.settings import settings


def find_ffmpeg() -> str:
    """Locate the ffmpeg executable. Raises FileNotFoundError if missing."""
    ffmpeg_exe = shutil.which("ffmpeg") or r"C:\ffmpeg\bin\ffmpeg.exe"
    if not Path(ffmpeg_exe).exists():
        raise FileNotFoundError(
            "FFmpeg not found. Install FFmpeg and add it to PATH, "
            "or place it at C:\\ffmpeg\\bin\\ffmpeg.exe"
        )
    return ffmpeg_exe


def is_video_file(file_path: str | Path) -> bool:
    """Return True if the file extension is a supported video format."""
    ext = Path(file_path).suffix.lower().lstrip(".")
    return ext in settings.supported_video_formats_list


def extract_audio_from_video(
    video_path: str | Path,
    output_dir: Path | None = None,
    sample_rate: int = 16000,
    timeout_sec: int = 1800,
) -> Path:
    """
    Extract the audio track from a video file as 16kHz mono WAV.

    Args:
        video_path:   Path to the source video (mp4, mov, mkv, webm, ...).
        output_dir:   Where to write the WAV. Defaults to <video_parent>/extracted/
        sample_rate:  Target sample rate — 16kHz matches Whisper.
        timeout_sec:  Max seconds allowed for FFmpeg (default 30 min, enough for
                      multi-hour meeting recordings).

    Returns:
        Path to the extracted WAV file.

    Raises:
        FileNotFoundError: video or FFmpeg is missing.
        RuntimeError:      FFmpeg failed or the file has no audio track.
    """
    video_path = Path(video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    ffmpeg_exe = find_ffmpeg()

    if output_dir is None:
        output_dir = video_path.parent / "extracted"
    output_dir.mkdir(parents=True, exist_ok=True)

    wav_path = output_dir / f"{video_path.stem}.wav"

    cmd = [
        ffmpeg_exe, "-y",
        "-loglevel", "error",
        "-i", str(video_path),
        "-vn",                     # drop video stream
        "-ac", "1",                # mono
        "-ar", str(sample_rate),   # target sample rate
        "-acodec", "pcm_s16le",    # 16-bit PCM WAV
        str(wav_path),
    ]

    logger.info(f"Extracting audio: {video_path.name} → {wav_path.name}")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"FFmpeg timed out after {timeout_sec}s while extracting "
            f"audio from {video_path.name}"
        )

    if result.returncode != 0:
        stderr_tail = (result.stderr or "").strip().splitlines()
        msg = stderr_tail[-1] if stderr_tail else "unknown ffmpeg error"
        raise RuntimeError(f"FFmpeg failed to extract audio: {msg}")

    if not wav_path.exists() or wav_path.stat().st_size < 100:
        raise RuntimeError(
            f"Audio extraction produced an empty file — "
            f"the video may have no audio track: {video_path.name}"
        )

    size_mb = wav_path.stat().st_size / (1024 * 1024)
    logger.info(f"Extracted {size_mb:.1f} MB WAV from {video_path.name}")
    return wav_path
