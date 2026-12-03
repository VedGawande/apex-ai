"""Google Gemini HTTP client with model fallback and knowledge-base fallback."""

import logging
from typing import Any
import httpx

from app.config import Settings
from app.knowledge import build_fallback_reply, format_context_for_prompt

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
RETRYABLE_STATUS_CODES = {404, 429}


def build_system_prompt(business_name: str, kb_context: str) -> str:
    """Build system instructions combining grounded academy facts with general AI guidance."""
    return (
        f"You are the helpful business assistant for {business_name}, an "
        "AI/LLM/Data Science/Automation training academy.\n\n"
        "Follow these rules:\n"
        "1. Use the provided knowledge base context for facts about courses, fees, "
        "duration, eligibility, and contact details. Never invent prices, dates, "
        "batches, or policies; if a specific business fact is missing, say you do not "
        "have it and suggest contacting the team or filling the lead form.\n"
        "2. You MAY use your own general knowledge to answer questions related to AI, "
        "machine learning, data science, programming, automation, careers, "
        "internships, and learning paths, so the user gets a genuinely helpful answer. "
        "Keep answers clear and concise.\n"
        "3. If a question is clearly unrelated to the business or these topics, "
        "politely decline in one sentence and steer back to how you can help.\n"
        "4. When the user shows interest in joining or enquiring, invite them to fill "
        "the lead form on the page.\n\n"
        "Knowledge Base Context:\n"
        f"{kb_context}"
    )


def _extract_reply_text(payload: dict[str, Any]) -> str | None:
    """Pull the text reply out of a Gemini generateContent JSON payload."""
    candidates = payload.get("candidates") or []
    if not candidates:
        return None
    parts = candidates[0].get("content", {}).get("parts") or []
    texts = [part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text")]
    combined = "\n".join(texts).strip()
    return combined or None


def _should_fallback_status(status_code: int) -> bool:
    """Return True when Gemini responds with 404, 429, or any 5xx status."""
    return status_code in RETRYABLE_STATUS_CODES or 500 <= status_code < 600


async def _call_gemini_model(
    client: httpx.AsyncClient,
    *,
    api_key: str,
    model: str,
    system_prompt: str,
    history: list[dict[str, str]],
    user_message: str,
) -> tuple[str | None, bool]:
    """Call a single Gemini model and return (reply_text, should_try_next_model)."""
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    contents: list[dict[str, Any]] = [
        {"role": msg["role"], "parts": [{"text": msg["text"]}]}
        for msg in history
    ]
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 500,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    try:
        response = await client.post(url, json=body, headers=headers)
    except httpx.HTTPError as exc:
        logger.warning("Gemini network error for model %s: %s", model, exc)
        return None, True

    if response.status_code == 200:
        try:
            text = _extract_reply_text(response.json())
        except ValueError:
            logger.warning("Invalid JSON from Gemini model %s", model)
            return None, True
        if text:
            return text, False
        logger.warning("Empty reply from Gemini model %s", model)
        return None, True

    logger.warning(
        "Gemini model %s returned HTTP %s", model, response.status_code
    )
    if _should_fallback_status(response.status_code):
        return None, True

    # Non-retryable client error (e.g. 400/401/403): do not hammer remaining models.
    return None, False


async def generate_chat_reply(
    *,
    user_message: str,
    history: list[dict[str, str]],
    kb_data: dict[str, Any],
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[str, str]:
    """Return (reply_text, source) using Gemini with automatic KB fallback."""
    kb_context = format_context_for_prompt(user_message, kb_data, top_k=4)
    models = settings.all_gemini_models

    if not settings.gemini_api_key or not models:
        return build_fallback_reply(user_message, kb_data, settings.business_name), "knowledge_base"

    system_prompt = build_system_prompt(settings.business_name, kb_context)

    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0)
    try:
        for model in models:
            reply, try_next = await _call_gemini_model(
                client,
                api_key=settings.gemini_api_key,
                model=model,
                system_prompt=system_prompt,
                history=history,
                user_message=user_message,
            )
            if reply:
                return reply, "gemini"
            if not try_next:
                break
    finally:
        if owns_client:
            await client.aclose()

    return build_fallback_reply(user_message, kb_data, settings.business_name), "knowledge_base"
