"""Refinement Agent — uses Qwen2.5-14B GGUF → GPT-4o-mini → local T5 (fallback chain)."""

import asyncio
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus


from pathlib import Path

# ── Local T5 model (kept as fallback, DO NOT DELETE) ────────────────────────
MODEL_NAME = "pszemraj/grammar-synthesis-small"
_refinement_pipeline = None
BASE_DIR = Path(__file__).resolve().parents[2]
LOCAL_MODEL_PATH = str(BASE_DIR / "models" / "grammar")


def _get_local_model():
    global _refinement_pipeline
    if _refinement_pipeline is None:
        import os
        from transformers import pipeline as hf_pipeline
        model_source = (
            LOCAL_MODEL_PATH
            if os.path.isdir(LOCAL_MODEL_PATH) and any(
                f.endswith(".bin") or f.endswith(".safetensors")
                for f in os.listdir(LOCAL_MODEL_PATH)
            )
            else MODEL_NAME
        )
        logger.info(f"Loading local RefinementModel from: {model_source}")
        _refinement_pipeline = hf_pipeline(
            "text2text-generation", model=model_source, device=-1, max_length=256
        )
        logger.info("Local RefinementModel loaded successfully.")
    return _refinement_pipeline


# ── GGUF (Mistral / Qwen) ────────────────────────────────────────────────────

def _refine_with_gguf(text: str) -> str:
    from app.agents.gguf_loader import gguf_chat
    words = text.split()
    chunk_size = 800  # same as GPT version
    chunks = [" ".join(words[i:i + chunk_size]) for i in range(0, len(words), chunk_size)]

    refined_chunks = []
    for chunk in chunks:
        if len(chunk.strip()) < 10:
            refined_chunks.append(chunk)
            continue
        try:
            result = gguf_chat(
                system_prompt=(
                    "You are a professional transcript editor for sales call recordings. "
                    "Fix grammar, punctuation, capitalization, and run-on sentences. "
                    "Preserve ALL original words — do NOT summarize or add content. "
                    "Correctly capitalize proper nouns. Return only the corrected transcript."
                ),
                user_prompt=f"Clean this transcript:\n\n{chunk}",
                max_tokens=1200,
                temperature=0.1,
            )
            refined_chunks.append(result)
        except Exception as e:
            logger.warning(f"GGUF refinement chunk error: {e} — keeping original")
            refined_chunks.append(chunk)

    return " ".join(refined_chunks)


# ── GPT-4o-mini ───────────────────────────────────────────────────────────────

def _refine_with_gpt(text: str, api_key: str) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    words = text.split()
    chunk_size = 800
    chunks = [" ".join(words[i:i + chunk_size]) for i in range(0, len(words), chunk_size)]
    refined_chunks = []
    for chunk in chunks:
        if len(chunk.strip()) < 10:
            refined_chunks.append(chunk)
            continue
        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": (
                        "You are a professional transcript editor for sales call recordings. "
                        "Fix grammar, punctuation, capitalization, and run-on sentences. "
                        "Preserve ALL original words — do NOT summarize or add content. "
                        "Correctly capitalize proper nouns. Return only the corrected transcript."
                    )},
                    {"role": "user", "content": f"Clean this transcript:\n\n{chunk}"},
                ],
                max_tokens=1200,
                temperature=0.1,
            )
            refined_chunks.append(response.choices[0].message.content.strip())
        except Exception as e:
            logger.warning(f"GPT refinement chunk error: {e} — keeping original")
            refined_chunks.append(chunk)
    return " ".join(refined_chunks)


# ── Local T5 fallback ────────────────────────────────────────────────────────

def _chunk_text(text: str, max_words: int = 120) -> list[str]:
    words = text.split()
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]


def _refine_with_local(text: str) -> str:
    model = _get_local_model()
    refined_chunks = []
    for chunk in _chunk_text(text):
        if len(chunk.strip()) < 10:
            refined_chunks.append(chunk)
            continue
        try:
            out = model(chunk, max_new_tokens=180, do_sample=False, truncation=True)
            refined = out[0]["generated_text"].strip()
            if len(refined) < len(chunk) * 0.4:
                refined = chunk
        except Exception as e:
            logger.warning(f"Local refinement chunk error: {e}")
            refined = chunk
        refined_chunks.append(refined)
    return " ".join(refined_chunks)


# ── Agent ─────────────────────────────────────────────────────────────────────

class RefinementAgent(BaseAgent):
    """
    Cleans and corrects raw Whisper transcript.

    Priority chain:
      1. Qwen2.5-14B GGUF (local, free) — if models/qwen14b/ files exist
      2. GPT-4o-mini (API)              — if OPENAI_API_KEY set in .env
      3. Local T5 grammar-synthesis     — always available fallback
    """

    def __init__(self):
        super().__init__("RefinementAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        from app.core.models import TranscriptionResult
        from config.settings import settings
        from app.agents.gguf_loader import is_gguf_available

        result: TranscriptionResult = input_data["transcription"]
        raw_text = result.full_text.strip()

        if not raw_text:
            self._log(AgentStatus.RUNNING, "No text to refine — skipping")
            result.refined_text = ""
            return input_data

        word_count = len(raw_text.split())
        self._log(AgentStatus.RUNNING, f"Refining transcript ({word_count} words)...")

        refined_text = raw_text  # safe default
        try:
            if is_gguf_available():
                # ── Priority 1: GGUF (Mistral / Qwen) ──
                from app.agents.gguf_loader import get_active_model_name
                self._log(AgentStatus.RUNNING, f"Using {get_active_model_name() or 'GGUF model'} for refinement...")
                loop = asyncio.get_running_loop()
                refined_text = await loop.run_in_executor(None, _refine_with_gguf, raw_text)
                self._log(AgentStatus.SUCCESS,
                          f"GGUF refinement complete: {word_count} → {len(refined_text.split())} words")

            elif settings.openai_api_key.strip():
                # ── Priority 2: GPT-4o-mini ──
                self._log(AgentStatus.RUNNING, "Using GPT-4o-mini for refinement...")
                loop = asyncio.get_running_loop()
                refined_text = await loop.run_in_executor(
                    None, _refine_with_gpt, raw_text, settings.openai_api_key.strip()
                )
                self._log(AgentStatus.SUCCESS,
                          f"GPT refinement complete: {word_count} → {len(refined_text.split())} words")

            else:
                # ── Priority 3: Local T5 ──
                self._log(AgentStatus.RUNNING, "Using local grammar model...")
                loop = asyncio.get_running_loop()
                refined_text = await loop.run_in_executor(None, _refine_with_local, raw_text)
                self._log(AgentStatus.SUCCESS,
                          f"Local refinement complete: {word_count} → {len(refined_text.split())} words")

        except Exception as e:
            logger.error(f"RefinementAgent error: {e} — using raw text")
            self._log(AgentStatus.FAILED, f"Refinement failed: {e} — using raw text")
            refined_text = raw_text

        result.refined_text = refined_text
        return {**input_data, "transcription": result}

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        return kwargs
