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
_HELP_WORDS = {"help", "madad", "मदद", "உதவி", "సహాయం", "ಸಹಾಯ"}
_REPEAT_KEYWORDS = (
    "repeat", "say again", "pardon",
    "दोहराओ", "फिर से बोलो",
    "மீண்டும் சொல்லு", "மறுபடியும் சொல்லு",
    "మళ్ళీ చెప్పు", "ಮತ್ತೆ ಹೇಳಿ",
)
_CONFIRM_WORDS = (
    "yes", "approve", "confirm", "ok", "okay", "haan",
    "हाँ", "मंजूर", "ठीक है",
    "சரி", "ஓகே", "ஆம்",
    "అవును", "సరే", "ఆమోదించు",
    "ಹೌದು", "ಸರಿ", "ಒಪ್ಪಿಗೆ",
)
_REJECT_WORDS = (
    "no", "reject", "decline", "keep draft", "keep as draft", "nahi",
    "नहीं", "ड्राफ्ट",
    "வேண்டாம்", "டிராஃப்ட்",
    "వద్దు", "డ్రాఫ్ట్",
    "ಬೇಡ", "ಡ್ರಾಫ್ಟ್",
)
_PRICE_HISTORY_KEYWORDS = (
    "rate", "price", "रेट", "भाव", "ரேட்", "விலை", "రేటు", "ధర", "ರೇಟ್", "ದರ",
)
_RECONCILIATION_KEYWORDS = (
    "difference", "discrepancy", "reconciliation", "reconcile", "shortage", "mismatch",
    "फर्क", "अंतर", "मिलान",
    "வித்தியாசம்", "கணக்கு",
    "తేడా", "వ్యత్యాసం",
    "ವ್ಯತ್ಯಾಸ", "ಲೆಕ್ಕ",
)
_CLAIM_KEYWORDS = (
    "report", "claim",
    "रिपोर्ट", "क्लेम", "दावा",
    "ரிப்போர்ட்", "அறிக்கை", "கிளைம்",
    "రిపోర్ట్", "క్లెయిమ్",
    "ರಿಪೋರ್ಟ್", "ಕ್ಲೈಮ್",
)
_RECEIVED_KEYWORDS = (
    "received", "damaged", "good", "damage", "broken",
    "मिला", "अच्छा", "खराब", "टूटा",
    "வந்தது", "நல்லது", "டேமேஜ்", "சேதம்",
    "వచ్చింది", "మంచిది", "డ్యామేజ్", "చెడిపోయిన",
    "ಬಂದಿದೆ", "ಒಳ್ಳೆಯದು", "ಡ್ಯಾಮೇಜ್", "ಹಾಳಾದ",
)
_DAMAGED_KEYWORDS = (
    "damaged", "damage", "bad", "broken",
    "खराब", "टूटा",
    "டேமேஜ்", "சேதம்", "பாழான",
    "డ్యామేజ్", "చెడిపోయిన",
    "ಡ್ಯಾಮೇಜ್", "ಹಾಳಾದ",
)
_START_DELIVERY_TRIGGERS = (
    ("start", ("delivery", "receiving", "session")),
    ("open", ("delivery", "receiving")),
    ("begin", ("delivery", "receiving")),
    ("शुरू", ("डिलीवरी", "रिसीविंग")),
    ("தொடங்கு", ("டெலிவரி",)),
    ("ஆரம்பி", ("டெலிவரி",)),
    ("ప్రారంభించు", ("డెలివరీ",)),
    ("మొదలుపెట్టు", ("డెలివరీ",)),
    ("ಪ್ರಾರಂಭಿಸಿ", ("ಡೆಲಿವರಿ",)),
    ("ಶುರು", ("ಡೆಲಿವರಿ",)),
)

_NAME_STOP_WORDS = (
    "how much does", "how much", "does", "owe", "owes", "balance", "pending", "baaki",
    "evvalavu", "kitna", "ka", "ku", "hai", "he", "the", "of",
    "का", "कितना", "बाकी", "बकाया", "है",
    "எவ்வளவு", "பாக்கி", "எந்த", "బాకీ", "ఉంది", "ಎಷ್ಟು", "ಬಾಕಿ", "ಇದೆ",
)

_SUPPLIER_STOP_WORDS = (
    "start", "open", "begin", "receiving", "delivery", "session", "for", "from", "of", "the",
    "डिलीवरी", "रिसीविंग", "शुरू", "करो", "की", "का", "से", "सत्र",
    "டெலிவரி", "தொடங்கு", "ஆரம்பி", "கிட்ட", "இருந்து",
    "డెలివరీ", "ప్రారంభించు", "మొదలుపెట్టు", "నుండి", "కోసం",
    "ಡೆಲಿವರಿ", "ಪ್ರಾರಂಭಿಸಿ", "ಶುರು", "ಮಾಡಿ", "ಇಂದ", "ಗಾಗಿ",
)

_PRICE_NOISE_WORDS = (
    "what was", "what is", "was", "is", "the", "last", "previous", "rate", "price", "of", "for",
    "पिछला", "आखिरी", "रेट", "भाव", "क्या", "था", "है", "का", "की", "के",
    "போன", "கடைசி", "முந்தைய", "ரேட்", "விலை", "என்ன",
    "చివరి", "మునుపటి", "రేటు", "ధర", "ఎంత",
    "ಹಿಂದಿನ", "ಕೊನೆಯ", "ರೇಟ್", "ದರ", "ಎಷ್ಟು",
)


def _strip_tokens(text: str, phrases: tuple[str, ...]) -> str:
    cleaned = re.sub(r"[?!.,।]+", " ", text.strip())
    for phrase in sorted(phrases, key=len, reverse=True):
        cleaned = re.sub(
            rf"(?:^|\s){re.escape(phrase)}(?=\s|$)",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
    return " ".join(cleaned.split())


def _has_token(normalized: str, word: str) -> bool:
    return bool(re.search(rf"(?:^|\s|[?!.,।]){re.escape(word)}(?=\s|$|[?!.,।])", normalized))


def _extract_customer_name(text: str) -> str:
    return _strip_tokens(text, _NAME_STOP_WORDS)


def _extract_supplier_name(text: str) -> str:
    return _strip_tokens(text, _SUPPLIER_STOP_WORDS)


def _extract_price_history_slots(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"[?!.,।]+", " ", text.strip())
    cleaned = " ".join(cleaned.split())
    supplier: str | None = None
    product_part = cleaned

    # English: "... from <supplier>"
    m_en = re.search(r"\bfrom\s+(.+)$", cleaned, flags=re.IGNORECASE)
    if m_en:
        supplier = _strip_tokens(m_en.group(1), _PRICE_NOISE_WORDS)
        product_part = cleaned[: m_en.start()]
    else:
        # Indic postpositions: "<supplier> से/கிட்ட/இருந்து/నుండి/ఇಂದ <rest>"
        for sep in ("से", "கிட்ட", "இருந்து", "నుండి", "దగ్గర", "ಇಂದ", "ಹತ್ತಿರ", "ನಿಂದ"):
            pattern = rf"^(.+?)\s+{re.escape(sep)}\s+(.+)$"
            m_ind = re.match(pattern, cleaned)
            if m_ind:
                supplier = _strip_tokens(m_ind.group(1), _PRICE_NOISE_WORDS)
                product_part = m_ind.group(2)
                break

    product = _strip_tokens(product_part, _PRICE_NOISE_WORDS)
    slots: dict[str, Any] = {}
    if product:
        slots["product"] = product
    if supplier:
        slots["supplier"] = supplier
    return slots


def _extract_received_items(text: str) -> list[dict[str, Any]]:
    # Split clauses by comma, semicolon, or conjunctions
    clauses = re.split(r"[,;]+|\s+(?:and|और|மற்றும்|మరియు|ಮತ್ತು)\s+", text.strip())
    items: list[dict[str, Any]] = []
    for clause in clauses:
        part = re.sub(r"[?!.,।]+", " ", clause).strip()
        if not part:
            continue
        matches = list(re.finditer(r"(\d+)\s*([^\d]*)", part))
        if not matches:
            continue
        product = part[: matches[0].start()].strip()
        if not product:
            continue
        accepted = 0
        damaged = 0
        for m in matches:
            qty = int(m.group(1))
            label = m.group(2).strip().lower()
            if any(dk in label for dk in _DAMAGED_KEYWORDS):
                damaged += qty
            else:
                accepted += qty
        items.append({"product": product, "accepted": accepted, "damaged": damaged})
    return items


def route_utterance(text: str) -> RouteDecision:
    """Route an owner utterance deterministically using per-language rules."""
    normalized = " ".join(text.strip().lower().split())
    stripped = re.sub(r"[?!.,।]+", "", normalized).strip()

    if stripped in _STOP_WORDS:
        return RouteDecision(intent=Intent.STOP, slots={})
    if stripped in _HELP_WORDS:
        return RouteDecision(intent=Intent.HELP, slots={})
    if any(kw in normalized for kw in _REPEAT_KEYWORDS):
        return RouteDecision(intent=Intent.REPEAT, slots={})

    if any(kw in normalized for kw in _PRICE_HISTORY_KEYWORDS):
        return RouteDecision(intent=Intent.PRICE_HISTORY, slots=_extract_price_history_slots(text))

    for head, nouns in _START_DELIVERY_TRIGGERS:
        if head in normalized and any(noun in normalized for noun in nouns):
            supplier = _extract_supplier_name(text)
            slots = {"supplier": supplier} if supplier else {}
            return RouteDecision(intent=Intent.START_RECEIVING, slots=slots)

    if any(kw in normalized for kw in _RECEIVED_KEYWORDS) and re.search(r"\d+", normalized):
        items = _extract_received_items(text)
        return RouteDecision(intent=Intent.RECORD_RECEIVED, slots={"items": items})

    if any(kw in normalized for kw in _RECONCILIATION_KEYWORDS):
        return RouteDecision(intent=Intent.SHOW_RECONCILIATION, slots={})

    if any(kw in normalized for kw in _CLAIM_KEYWORDS):
        return RouteDecision(intent=Intent.PROPOSE_CLAIM, slots={})

    if any(word in normalized for word in _BALANCE_KEYWORDS):
        name = _extract_customer_name(text) or "Ramesh"
        return RouteDecision(intent=Intent.CUSTOMER_BALANCE, slots={"name": name})

    if any(_has_token(normalized, w) for w in _REJECT_WORDS):
        digit_match = re.search(r"\d+", normalized)
        if digit_match:
            return RouteDecision(intent=Intent.CORRECT, slots={"qty": int(digit_match.group(0))})
        return RouteDecision(intent=Intent.REJECT, slots={})

    if any(_has_token(normalized, w) for w in _CONFIRM_WORDS):
        return RouteDecision(intent=Intent.CONFIRM, slots={})

    return RouteDecision(intent=Intent.HELP, slots={"unmatched": text})
