"""Deterministic rule-based intent router (LLM only as fallback; never computes money)."""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import yaml

from app.agent.intents import Intent


_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_LANG_TO_TEMPLATE = {
    "en-IN": "en.yaml",
    "hi-IN": "hi.yaml",
    "ta-IN": "ta.yaml",
    "te-IN": "te.yaml",
    "kn-IN": "kn.yaml",
}


def load_templates(language: str) -> dict[str, str]:
    filename = _LANG_TO_TEMPLATE.get(language, "en.yaml")
    with (_TEMPLATES_DIR / filename).open("r", encoding="utf-8") as handle:
        return dict(yaml.safe_load(handle) or {})


@dataclass(frozen=True)
class RouteDecision:
    intent: Intent
    slots: dict[str, Any]
    source: str = "rules"


_BALANCE_KEYWORDS = (
    "balance", "owe", "owes", "pending", "baaki", "bakaya", "due",
    "बाकी", "बकाया", "பாக்கி", "బాకీ", "ಬಾಕಿ",
)
_STOP_WORDS = {"stop", "cancel", "ruko", "रुको", "நிறுத்து", "ఆపు", "ನಿಲ್ಲಿಸು"}
_HELP_WORDS = {"help", "madad", "உதவி", "సహాయం", "ಸಹಾಯ"}
_CONFIRM_WORDS = ("yes", "approve", "haan", "हाँ", "मंजूर", "சரி", "ஓகே", "అవును", "ಹೌದು")
_REJECT_WORDS = ("no", "nahi", "नहीं", "வேண்டாம்", "వద్దు", "ಬೇಡ", "keep draft", "keep as draft")

_NAME_STOP_WORDS = (
    "how much does", "how much", "does", "owe", "owes", "balance", "pending", "baaki",
    "evvalavu", "kitna", "ka", "ku", "hai", "he", "the", "of",
    "का", "कितना", "बाकी", "बकाया", "है",
    "எவ்வளவு", "பாக்கி", "எంత", "బాకీ", "ఉంది", "ಎಷ್ಟು", "ಬಾಕಿ", "ಇದೆ",
)


def _extract_customer_name(text: str) -> str:
    cleaned = re.sub(r"[?!.,।]+", " ", text.strip())
    for phrase in sorted(_NAME_STOP_WORDS, key=len, reverse=True):
        cleaned = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", " ", cleaned, flags=re.IGNORECASE)
    return " ".join(cleaned.split())


def route_utterance(text: str) -> RouteDecision:
    """Route an owner utterance deterministically using per-language rules."""
    normalized = " ".join(text.strip().lower().split())
    stripped = re.sub(r"[?!.,।]+", "", normalized).strip()

    if stripped in _STOP_WORDS:
        return RouteDecision(intent=Intent.STOP, slots={})
    if stripped in _HELP_WORDS:
        return RouteDecision(intent=Intent.HELP, slots={})
    if "repeat" in normalized or "say again" in normalized:
        return RouteDecision(intent=Intent.REPEAT, slots={})

    if "rate" in normalized or "price" in normalized or "रेट" in normalized or "ரேட்" in normalized:
        return RouteDecision(intent=Intent.PRICE_HISTORY, slots={"raw": text})

    if ("start" in normalized and ("delivery" in normalized or "receiving" in normalized)) or (
        "डिलीवरी" in normalized and "शुरू" in normalized
    ) or ("டெலிவரி" in normalized and "தொடங்கு" in normalized):
        return RouteDecision(intent=Intent.START_RECEIVING, slots={"raw": text})

    if "received" in normalized or "damaged" in normalized or "मिला" in normalized or "வந்தது" in normalized:
        return RouteDecision(intent=Intent.RECORD_RECEIVED, slots={"raw": text})

    if "difference" in normalized or "discrepancy" in normalized or "फर्क" in normalized or "வித்தியாசம்" in normalized:
        return RouteDecision(intent=Intent.SHOW_RECONCILIATION, slots={})

    if "report" in normalized or "claim" in normalized or "रिपोर्ट" in normalized or "ரிப்போர்ட்" in normalized:
        return RouteDecision(intent=Intent.PROPOSE_CLAIM, slots={})

    if any(word in normalized for word in _BALANCE_KEYWORDS):
        name = _extract_customer_name(text) or "Ramesh"
        return RouteDecision(intent=Intent.CUSTOMER_BALANCE, slots={"name": name})

    if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", normalized) for w in _REJECT_WORDS):
        if re.search(r"\d+", normalized):
            return RouteDecision(intent=Intent.CORRECT, slots={"raw": text})
        return RouteDecision(intent=Intent.REJECT, slots={})

    if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", normalized) for w in _CONFIRM_WORDS):
        return RouteDecision(intent=Intent.CONFIRM, slots={})

    return RouteDecision(intent=Intent.HELP, slots={"unmatched": text})

