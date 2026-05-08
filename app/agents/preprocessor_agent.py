"""Preprocessor Agent — noise reduction, silence removal, resampling to 16kHz mono."""

import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import librosa
import soundfile as sf
import noisereduce as nr
from scipy.signal import butter, filtfilt
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus, PreprocessingResult
from config.settings import settings


class PreprocessorAgent(BaseAgent):
    """Cleans audio: noise reduction, silence removal, normalization, resampling."""

    def __init__(self):
        super().__init__("PreprocessorAgent")
        self.target_sr = settings.audio_sample_rate
        self.noise_strength = settings.noise_reduction_strength
        self.silence_thresh_db = settings.silence_threshold_db
        self.min_silence_ms = settings.min_silence_duration_ms

    async def process(self, input_data: dict, **kwargs) -> dict:
        """
        Input: dict from IngestionAgent with 'file_path'
        Output: dict with processed file path and preprocessing metadata
        """
        file_path = input_data["file_path"]
        self._log(AgentStatus.RUNNING, f"Loading audio: {file_path}")

        # Override params from retry adjustments
        noise_strength = kwargs.get("noise_strength", self.noise_strength)
        silence_thresh = kwargs.get("silence_thresh", self.silence_thresh_db)

        # Load audio with librosa (handles all formats via ffmpeg)
        audio, sr = librosa.load(file_path, sr=None, mono=True)
        original_duration = len(audio) / sr
        self._log(AgentStatus.RUNNING,
                  f"Loaded: {original_duration:.1f}s at {sr}Hz")

        # Step 1: Resample to 16kHz mono
        if sr != self.target_sr:
            audio = librosa.resample(audio, orig_sr=sr, target_sr=self.target_sr)
            sr = self.target_sr
            self._log(AgentStatus.RUNNING, f"Resampled to {self.target_sr}Hz")

        # Step 2: Noise reduction
        audio = self._reduce_noise(audio, sr, noise_strength)
        self._log(AgentStatus.RUNNING, "Noise reduction applied")

        # Step 3: Remove silence
        audio = self._remove_silence(audio, sr, silence_thresh)
        self._log(AgentStatus.RUNNING, "Silence removed")

        # Step 4: Normalize audio levels
        audio = self._normalize(audio)
        self._log(AgentStatus.RUNNING, "Audio normalized")

        # Step 5: Apply bandpass filter for speech (300Hz - 3400Hz)
        audio = self._bandpass_filter(audio, sr, low=300, high=3400)

        processed_duration = len(audio) / sr

        # Save processed audio
        processed_path = self._save_processed(audio, sr, file_path)

        result = {
            **input_data,
            "processed_path": str(processed_path),
            "original_duration": original_duration,
            "processed_duration": processed_duration,
            "sample_rate": sr,
            "preprocessing": PreprocessingResult(
                original_path=file_path,
                processed_path=str(processed_path),
                original_duration=original_duration,
                processed_duration=processed_duration,
                sample_rate=sr
            )
        }

        self._log(
            AgentStatus.RUNNING,
            f"Preprocessed: {original_duration:.1f}s → {processed_duration:.1f}s "
            f"({((1 - processed_duration/max(original_duration, 0.01))*100):.0f}% reduced)"
        )
        return result

    def _reduce_noise(self, audio: np.ndarray, sr: int,
                      strength: float) -> np.ndarray:
        """Apply spectral-gating noise reduction."""
        try:
            reduced = nr.reduce_noise(
                y=audio,
                sr=sr,
                prop_decrease=strength,
                stationary=False,
                n_fft=2048,
                hop_length=512
            )
            return reduced
        except Exception as e:
            logger.warning(f"Noise reduction failed, using original: {e}")
            return audio

    def _remove_silence(self, audio: np.ndarray, sr: int,
                        threshold_db: int) -> np.ndarray:
        """Remove silent segments from audio."""
        # Detect non-silent intervals
        intervals = librosa.effects.split(
            audio,
            top_db=abs(threshold_db),
            frame_length=2048,
            hop_length=512
        )

        if len(intervals) == 0:
            return audio

        # Concatenate non-silent parts with small fade
        min_silence_samples = int(self.min_silence_ms * sr / 1000)
        fade_samples = min(int(0.01 * sr), 160)  # 10ms fade

        parts = []
        for start, end in intervals:
            segment = audio[start:end]
            # Apply fade in/out to avoid clicks
            if len(segment) > 2 * fade_samples:
                segment[:fade_samples] *= np.linspace(0, 1, fade_samples)
                segment[-fade_samples:] *= np.linspace(1, 0, fade_samples)
            parts.append(segment)
            # Add tiny silence between segments
            parts.append(np.zeros(min(fade_samples, min_silence_samples)))

        return np.concatenate(parts) if parts else audio

    def _normalize(self, audio: np.ndarray) -> np.ndarray:
        """Normalize audio to -3dB peak."""
        peak = np.max(np.abs(audio))
        if peak > 0:
            target_peak = 10 ** (-3 / 20)  # -3 dB
            audio = audio * (target_peak / peak)
        return audio

    def _bandpass_filter(self, audio: np.ndarray, sr: int,
                         low: int = 300, high: int = 3400) -> np.ndarray:
        """Apply bandpass filter for speech frequency range."""
        try:
            nyquist = sr / 2
            low_norm = low / nyquist
            high_norm = min(high / nyquist, 0.99)
            b, a = butter(4, [low_norm, high_norm], btype='band')
            return filtfilt(b, a, audio).astype(np.float32)
        except Exception:
            return audio

    def _save_processed(self, audio: np.ndarray, sr: int,
                        original_path: str) -> Path:
        """Save processed audio as WAV."""
        original = Path(original_path)
        processed_dir = original.parent / "processed"
        processed_dir.mkdir(exist_ok=True)
        processed_path = processed_dir / f"{original.stem}_processed.wav"
        sf.write(str(processed_path), audio, sr)
        return processed_path

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        """Relax preprocessing on retries."""
        kwargs["noise_strength"] = max(0.3, self.noise_strength - 0.15 * retry_num)
        kwargs["silence_thresh"] = self.silence_thresh_db - 10 * retry_num
        logger.info(
            f"Retry #{retry_num}: noise_strength={kwargs['noise_strength']}, "
            f"silence_thresh={kwargs['silence_thresh']}"
        )
        return kwargs
