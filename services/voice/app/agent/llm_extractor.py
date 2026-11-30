"""Minimal, schema-validated Sarvam LLM fallback for unmatched multilingual utterances.

Safety invariants:
- Called ONLY when deterministic rules do not match and SARVAM_API_KEY is configured.
- Returns strictly schema-validated intent + slot names only.
- Never calculates money, never fabricates customers or balances, never writes to DB.
- Any timeout, HTTP error, or validation failure returns None so deterministic fallback wins.
"""

import json
import logging
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.agent.intents import Intent
from app.agent.router import RouteDecision
from app.config import Settings

logger = logging.getLogger(__name__)

_SARVAM_CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
_SARVAM_LLM_MODEL = "sarvam-105b-conversations"
_SYSTEM_PROMPT = (
    "You classify Indian kirana shop owner commands in English, Tamil, Hindi, Telugu, Kannada, or mixed script. "
    "Return ONLY a single JSON object with keys: "
    '{"intent": "customer_balance"|"price_history"|"stop"|"repeat"|"help", '
    '"customer_name": string, "product_query": string}. '
    "Extract only the person or product name actually mentioned by the speaker (transliterate to Latin if helpful, "
    "or keep as spoken). Never invent names, numbers, or balances."
)


class StructuredIntentPayload(BaseModel):
    intent: Literal["customer_balance", "price_history", "stop", "repeat", "help"]
    customer_name: str = Field(default="", max_length=120)
    product_query: str = Field(default="", max_length=120)


def _extract_json_object(content: str) -> dict[str, object] | None:
    text = content.strip()
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


async def extract_intent_with_sarvam_llm(
    text: str,
    language: str,
    settings: Settings,
    *,
    client: httpx.AsyncClient | None = None,
) -> RouteDecision | None:
    """Fallback structured intent extraction via Sarvam LLM; returns None on any error."""
    if settings.is_demo_mode or not settings.sarvam_api_key:
        return None
    api_key = settings.sarvam_api_key.get_secret_value().strip()
    if not api_key or not text.strip():
        return None

    payload = {
        "model": _SARVAM_LLM_MODEL,
        "temperature": 0,
        "max_tokens": 120,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"Language: {language}\nUtterance: {text.strip()}"},
        ],
    }
    headers = {
        "api-subscription-key": api_key,
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        if client is not None:
            resp = await client.post(_SARVAM_CHAT_URL, json=payload, headers=headers, timeout=4.0)
        else:
            async with httpx.AsyncClient() as http_client:
                resp = await http_client.post(_SARVAM_CHAT_URL, json=payload, headers=headers, timeout=4.0)
        if resp.status_code != 200:
            return None
        body = resp.json()
        choices = body.get("choices") or []
        if not choices:
            return None
        content = str(choices[0].get("message", {}).get("content") or "")
        raw_obj = _extract_json_object(content)
        if raw_obj is None:
            return None
        parsed = StructuredIntentPayload.model_validate(raw_obj)
    except (httpx.HTTPError, ValueError, ValidationError, KeyError, TypeError) as exc:
        logger.debug("Sarvam LLM fallback skipped: %s", exc.__class__.__name__)
        return None

    if parsed.intent == "customer_balance":
        return RouteDecision(
            intent=Intent.CUSTOMER_BALANCE,
            slots={"name": parsed.customer_name.strip()},
            source="sarvam_llm",
        )
    if parsed.intent == "price_history":
        return RouteDecision(
            intent=Intent.PRICE_HISTORY,
            slots={"raw": text, "query": parsed.product_query.strip()},
            source="sarvam_llm",
        )
    if parsed.intent == "stop":
        return RouteDecision(intent=Intent.STOP, slots={}, source="sarvam_llm")
    if parsed.intent == "repeat":
        return RouteDecision(intent=Intent.REPEAT, slots={}, source="sarvam_llm")
    return None
