"""Sentiment Agent — classifies sentiment using ProsusAI/finbert."""

import asyncio
from typing import Any
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.core.models import AgentStatus


# ── Lazy model singleton ────────────────────────────────────────────────────
_sentiment_pipeline = None

CONFIDENCE_THRESHOLD = 0.60   # Below this → flagged for manual review
LABEL_MAP = {
    "positive": "Positive",
    "negative": "Negative",
    "neutral":  "Neutral",
}


def _get_sentiment_model():
    """Load FinBERT once and cache it."""
    global _sentiment_pipeline
    if _sentiment_pipeline is None:
        from transformers import pipeline as hf_pipeline
        logger.info("Loading ProsusAI/finbert sentiment model...")
        _sentiment_pipeline = hf_pipeline(
            "sentiment-analysis",
            model="ProsusAI/finbert",
            device=-1,          # CPU
            truncation=True,
            max_length=512,
        )
        logger.info("SentimentModel loaded successfully.")
    return _sentiment_pipeline


# ── Core inference ───────────────────────────────────────────────────────────

def _predict_sentiment_sync(text: str) -> dict:
    """Run FinBERT on text synchronously (called in executor)."""
    model = _get_sentiment_model()

    # FinBERT max input is 512 tokens — truncate to ~380 words to be safe
    words = text.split()
    if len(words) > 380:
        text = " ".join(words[:380])

    try:
        result = model(text)[0]
        raw_label  = result["label"].lower()
        score      = round(float(result["score"]), 4)
        label      = LABEL_MAP.get(raw_label, raw_label.capitalize())
        flagged    = score < CONFIDENCE_THRESHOLD

        return {
            "sentiment":          label,
            "sentiment_score":    score,
            "sentiment_label_raw": raw_label,
            "flagged_for_review": flagged,
        }
    except Exception as e:
        logger.error(f"SentimentAgent inference error: {e}")
        return {
            "sentiment":          "Neutral",
            "sentiment_score":    0.0,
            "sentiment_label_raw": "neutral",
            "flagged_for_review": True,
        }


# ── Agent ────────────────────────────────────────────────────────────────────

class SentimentAgent(BaseAgent):
    """
    Classifies call sentiment using ProsusAI/finbert.

    Runs on the SUMMARY (preferred) to stay within FinBERT's 512-token limit.
    Falls back to refined_text, then full_text.

    Input:  dict with 'transcription' (TranscriptionResult)
    Output: same dict + sentiment fields added to transcription result
    """

    def __init__(self):
        super().__init__("SentimentAgent")

    async def process(self, input_data: dict, **kwargs) -> dict:
        from app.core.models import TranscriptionResult

        result: TranscriptionResult = input_data["transcription"]

        # Priority: refined_text → summary → full_text
        # Refined text preserves the ACTUAL emotional words spoken (better for sentiment accuracy)
        # Summary neutralizes tone into professional language (biases toward Neutral)
        source_text = (
            getattr(result, "refined_text", None)
            or getattr(result, "summary", None)
            or result.full_text
        ).strip()

        if not source_text:
            self._log(AgentStatus.RUNNING, "No text for sentiment — skipping")
            result.sentiment          = "Neutral"
            result.sentiment_score    = 0.0
            result.flagged_for_review = False
            return input_data

        self._log(
            AgentStatus.RUNNING,
            f"Analysing sentiment ({len(source_text.split())} words)..."
        )

        loop = asyncio.get_running_loop()
        sentiment_data = await loop.run_in_executor(
            None, _predict_sentiment_sync, source_text
        )

        result.sentiment          = sentiment_data["sentiment"]
        result.sentiment_score    = sentiment_data["sentiment_score"]
        result.flagged_for_review = sentiment_data["flagged_for_review"]

        flag_note = " ⚠ flagged for review" if sentiment_data["flagged_for_review"] else ""
        self._log(
            AgentStatus.SUCCESS,
            f"Sentiment: {result.sentiment} "
            f"(confidence: {result.sentiment_score:.2%}){flag_note}"
        )

        return {
            **input_data,
            "transcription": result,
        }

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        return kwargs
