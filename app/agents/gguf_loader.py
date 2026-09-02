"""Shared GGUF model loader using llama-cpp-python.

Model Priority (auto-selected based on which folder exists):
  1. Qwen2.5-14B-Instruct    Q4_K_M  ← BEST quality  (split files, ~9 GB)
  2. Mistral-7B-Instruct-v0.3 Q4_K_M ← FAST & good   (single file, ~4.4 GB)
  3. GPT-4o-mini (API)                ← if OPENAI_API_KEY set in .env
  4. Local BART / T5                  ← always available fallback

Loaded once into RAM and reused by both SummaryAgent and RefinementAgent.
"""

import os
from pathlib import Path
from loguru import logger

# ── Singleton ────────────────────────────────────────────────────────────────
_llm = None
_gguf_failed = False      # Set True if llama-cpp-python crashes
_active_model_name = ""   # For logging which model is active

# ── Model Paths (Project-relative resolution) ──────────────────────────────
BASE_DIR = Path(__file__).resolve().parents[2]

QWEN_CANDIDATES = [
    BASE_DIR / "qwen14b" / "qwen2.5-14b-instruct-q4_k_m-00001-of-00003.gguf",
    BASE_DIR / "models" / "qwen14b" / "qwen2.5-14b-instruct-q4_k_m-00001-of-00003.gguf",
]

MISTRAL_CANDIDATES = [
    BASE_DIR / "Mistral7b" / "Mistral-7B-Instruct-v0.3-Q4_K_M.gguf",
    BASE_DIR / "models" / "Mistral7b" / "Mistral-7B-Instruct-v0.3-Q4_K_M.gguf",
]


def _resolve_model_path() -> tuple[str, str]:
    """
    Return (path, name) of the first available GGUF model.
    Priority: Qwen2.5-14B → Mistral-7B
    """
    for qwen_p in QWEN_CANDIDATES:
        if qwen_p.is_file():
            return str(qwen_p), "Qwen2.5-14B-Instruct Q4_K_M"
    for mistral_p in MISTRAL_CANDIDATES:
        if mistral_p.is_file():
            return str(mistral_p), "Mistral-7B-Instruct-v0.3 Q4_K_M"
    return "", ""


def is_gguf_available() -> bool:
    """Return True if a GGUF model file exists AND hasn't crashed previously."""
    path, _ = _resolve_model_path()
    return bool(path) and not _gguf_failed


def get_gguf_model():
    """Load the GGUF model (singleton — loaded once, reused for all calls)."""
    global _llm, _gguf_failed, _active_model_name

    if _gguf_failed:
        raise RuntimeError("GGUF previously failed — using fallback")

    if _llm is None:
        model_path, model_name = _resolve_model_path()

        if not model_path:
            raise FileNotFoundError(
                "No GGUF model found. Expected one of:\n"
                f"  {MISTRAL_PATH}\n"
                f"  {QWEN_PATH}"
            )

        from llama_cpp import Llama

        logger.info(f"Loading GGUF model: {model_name} ...")
        try:
            _llm = Llama(
                model_path=model_path,
                n_ctx=8192,        # 8K tokens — handles long sales call transcripts
                n_threads=4,       # Intel i5 physical cores
                n_gpu_layers=0,    # CPU only
                verbose=False,
            )
            _active_model_name = model_name
            logger.info(f"GGUF model loaded: {model_name}")
        except Exception as e:
            _gguf_failed = True
            logger.error(
                f"GGUF load failed ({model_name}): {e}\n"
                "Falling back to GPT-4o-mini or local model."
            )
            raise

    return _llm


def get_active_model_name() -> str:
    return _active_model_name or "GGUF"


def gguf_chat(system_prompt: str, user_prompt: str,
              max_tokens: int = 600, temperature: float = 0.3) -> str:
    """Run a chat completion using the loaded GGUF model."""
    global _gguf_failed
    try:
        llm = get_gguf_model()
        output = llm.create_chat_completion(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return output["choices"][0]["message"]["content"].strip()
    except Exception as e:
        _gguf_failed = True
        raise RuntimeError(f"GGUF inference failed: {e}") from e
