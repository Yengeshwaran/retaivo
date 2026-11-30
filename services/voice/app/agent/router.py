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
    "balance", "outstanding", "owe", "owes", "pending", "baaki", "bakaya", "due",
    "बाकी", "बकाया", "बैलेंस", "उधार", "हिसाब",
    "பாக்கி", "நிலுவை", "நிலுவைத்", "தொகை", "பேலன்ஸ்",
    "బాకీ", "బ్యాలెన్స్", "నిల్వ",
    "ಬಾಕಿ", "ಬ್ಯಾಲೆನ್ಸ್", "ಉಳಿಕೆ",
)
_PRODUCT_KEYWORDS = (
    "rate", "price", "mrp", "cost", "costs",
    "रेट", "दाम", "कीमत",
    "ரேட்", "விலை",
    "ధర", "రేటు",
    "ಬೆಲೆ", "ರೇಟ್",
)
_BRAND_KEYWORDS = ("brand", "company", "maker", "பிராண்ட்", "ब्रांड", "कंपनी", "బ్రాండ్", "ಬ್ರ್ಯಾಂಡ್")
_PACK_SIZE_KEYWORDS = ("pack size", "pack", "size", "quantity", "weight", "volume", "அளவு", "பैक", "पैक", "साइज", "वजन", "ప్యాక్", "సైజ్", "ಪ್ಯಾಕ್", "ಗಾತ್ರ")
_PRONOUN_REF_RE = re.compile(
    r"(?:\b(?:this one|that one|its|it|the same)\b|இதன்|இதோட|அதன்|இதற்கு|इसका|इसकी|इसके|उसका|उसकी)",
    flags=re.IGNORECASE,
)
_UNIT_NORM_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(\d+)\s*(?:ml|millilitres?|milliliters?)\b", flags=re.IGNORECASE), r"\1 ml"),
    (re.compile(r"\b(\d+)\s*(?:l|ltrs?|litres?|liters?|lt)\b", flags=re.IGNORECASE), r"\1 l"),
    (re.compile(r"\b(\d+)\s*(?:kg|kgs?|kilos?|kilograms?)\b", flags=re.IGNORECASE), r"\1 kg"),
    (re.compile(r"\b(\d+)\s*(?:g|gm|gms|grams?)\b", flags=re.IGNORECASE), r"\1 g"),
)
_STOP_WORDS = {"stop", "cancel", "ruko", "रुको", "நிறுத்து", "ఆపు", "ನಿಲ್ಲಿಸು"}
_HELP_WORDS = {"help", "madad", "உதவி", "సహాయం", "ಸహాయ", "ಸಹಾಯ"}
_CONFIRM_WORDS = ("yes", "approve", "haan", "हाँ", "मंजूर", "சரி", "ஓகே", "అవును", "ಹೌದು")
_REJECT_WORDS = ("no", "nahi", "नहीं", "வேண்டாம்", "వద్దు", "ಬೇಡ", "keep draft", "keep as draft")

_NAME_STOP_WORDS = (
    # English
    "how much does", "how much is", "how much", "what is", "whats", "what",
    "tell me", "show me", "can you", "could you", "to pay",
    "does", "do", "is", "are", "tell", "me", "show", "check", "get", "find", "please",
    "owe", "owes", "owed", "outstanding", "balance", "pending", "due", "amount",
    "total", "current", "credit", "account", "remaining", "left", "customer",
    "for", "the", "of",
    # Transliterated / Hinglish / Tanglish
    "baaki", "bakaya", "evvalavu", "kitna", "ka", "ki", "ke", "ko", "par", "ku", "hai", "he",
    # Hindi
    "का", "की", "के", "को", "पर", "ने", "से", "कितना", "कितनी", "कितने",
    "बाकी", "बकाया", "बैलेंस", "उधार", "हिसाब", "है", "हैं", "क्या",
    "बताओ", "बताइए", "बताएं", "बतायें", "देखो", "चेक", "करो", "ग्राहक", "कस्टमर",
    # Tamil
    "இன்", "உடைய", "எவ்வளவு", "என்ன", "பாக்கி", "நிலுவைத்", "நிலுவை", "தொகை",
    "பேலன்ஸ்", "பணம்", "இருக்கு", "இருக்கிறது", "உள்ளது", "சொல்லு", "சொல்லுங்கள்",
    "காட்டு", "காட்டுங்கள்", "வைத்துள்ளார்", "வைத்திருக்கிறார்", "வாடிக்கையாளர்", "கஸ்டமர்",
    # Telugu
    "ఎంత", "బాకీ", "బ్యాలెన్స్", "నిల్వ", "ఉంది", "ఉన్నది", "చెప్పు", "చెప్పండి",
    "చూపించు", "కస్టమర్", "గారి", "యొక్క",
    # Kannada
    "ಎಷ್ಟು", "ಬಾಕಿ", "ಬ್ಯಾಲೆನ್ಸ್", "ಉಳಿಕೆ", "ಇದೆ", "ಇದ್ದಾರೆ", "ಹೇಳು", "ಹೇಳಿ",
    "ತೋರಿಸು", "ಗ್ರಾಹಕ", "ಗ್ರಾಹಕರ", "ಕಸ್ಟಮರ್", "ಅವರ",
)
_PRODUCT_STOP_WORDS = (
    "how much does", "how much is", "how much", "what is", "whats", "what",
    "tell me", "show me", "can you", "could you", "check", "find", "get", "please",
    "rate", "price", "mrp", "cost", "costs", "the", "of", "for", "is", "are", "does",
    "product", "item", "brand", "pack size", "size", "a", "an",
    "का", "की", "के", "रेट", "दाम", "कीमत", "क्या", "कितना", "कितनी", "है", "बताओ", "बताइए", "ब्रांड", "पैक", "साइज",
    "ரேட்", "விலை", "என்ன", "எவ்வளவு", "சொல்லு", "சொல்லுங்கள்", "பிராண்ட்", "அளவு", "பொருள்",
    "ధర", "రేటు", "ఎంత", "చెప్పు",
    "ಬೆಲೆ", "ರೇಟ್", "ಎಷ್ಟು", "ಹೇಳಿ",
)
_POSSESSIVE_RE = re.compile(r"(?:'|’)s\b", flags=re.IGNORECASE)
# Tamil attached genitive/dative suffixes: லக்ஷ்மியின் -> லக்ஷ்மி, குமாரின் -> குமார், ரமேஷுக்கு -> ரமேஷ்
_TAMIL_YIN_RE = re.compile(r"யின்(?=\s|[?!.,।:;\"'’\-()]|$)")
_TAMIL_IN_RE = re.compile(r"ின்(?=\s|[?!.,।:;\"'’\-()]|$)")
_TAMIL_UKKU_RE = re.compile(r"ுக்கு(?=\s|[?!.,।:;\"'’\-()]|$)")
_TAMIL_ODA_RE = re.compile(r"ோட(?=\s|[?!.,।:;\"'’\-()]|$)")


def _strip_phrases(text: str, stop_words: tuple[str, ...]) -> str:
    cleaned = re.sub(r"[?!.,।:;\"'’\-()]+", " ", text)
    for phrase in sorted(stop_words, key=len, reverse=True):
        # Use whitespace/edge boundaries rather than \w because combining marks (matras/viramas)
        # are non-\w in Python's re engine and would split Indic words incorrectly.
        cleaned = re.sub(
            rf"(?:(?<=^)|(?<=\s)){re.escape(phrase)}(?=$|\s)",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
    return " ".join(cleaned.split())


def _extract_customer_name(text: str) -> str:
    cleaned = _POSSESSIVE_RE.sub("", text.strip())
    cleaned = _TAMIL_YIN_RE.sub("", cleaned)
    cleaned = _TAMIL_IN_RE.sub("்", cleaned)
    cleaned = _TAMIL_UKKU_RE.sub("்", cleaned)
    cleaned = _TAMIL_ODA_RE.sub("்", cleaned)
    return _strip_phrases(cleaned, _NAME_STOP_WORDS)


def _extract_product_query(text: str) -> str:
    cleaned = _POSSESSIVE_RE.sub("", text.strip())
    return _strip_phrases(cleaned, _PRODUCT_STOP_WORDS)


def _normalize_selection_text(text: str) -> str:
    cleaned = re.sub(r"[?!.,।:;\"'’\-()]+", " ", text.strip().lower())
    for pattern, repl in _UNIT_NORM_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return " ".join(cleaned.split())


def _detect_product_attribute(normalized: str) -> str:
    if any(word in normalized for word in _BRAND_KEYWORDS):
        return "brand"
    if any(word in normalized for word in _PACK_SIZE_KEYWORDS):
        return "pack_size"
    if any(word in normalized for word in _PRODUCT_KEYWORDS) or "how much" in normalized:
        return "price"
    return "summary"


def _match_pending_product_candidate(
    text: str,
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Resolve short clarification replies like 'The 1 litre one' or 'the first one'."""
    if not candidates:
        return None
    norm = _normalize_selection_text(text)
    if not norm:
        return None

    # Explicit ordinal selection
    if re.search(r"\b(?:first|1st|one)\b", norm) and not re.search(r"\d+\s*(?:ml|l|kg|g)\b", norm):
        if "first" in norm or "1st" in norm:
            return candidates[0]
    if re.search(r"\b(?:second|2nd)\b", norm) and len(candidates) >= 2:
        return candidates[1]
    if re.search(r"\b(?:third|3rd)\b", norm) and len(candidates) >= 3:
        return candidates[2]

    # Strip filler words to compare against candidate name/brand/pack_size/unit
    stripped = re.sub(r"\b(?:the|one|please|give|me|i|mean|want|yes|that|this)\b", " ", norm)
    selection_tokens = [tok for tok in stripped.split() if tok]
    if not selection_tokens:
        return None

    matched: list[dict[str, Any]] = []
    for candidate in candidates:
        haystack = _normalize_selection_text(
            " ".join(
                str(candidate.get(key) or "")
                for key in ("name", "brand", "pack_size", "unit")
            )
        )
        # Match full phrase or all selection tokens
        if " ".join(selection_tokens) in haystack or all(tok in haystack.split() for tok in selection_tokens):
            matched.append(candidate)

    return matched[0] if len(matched) == 1 else None


def _match_pending_customer_candidate(
    text: str,
    candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Resolve short clarification replies like 'Ramesh Kumar' or 'Anna Nagar'."""
    if not candidates:
        return None
    norm = _normalize_selection_text(text)
    if not norm:
        return None
    if re.search(r"\b(?:first|1st)\b", norm):
        return candidates[0]
    if re.search(r"\b(?:second|2nd)\b", norm) and len(candidates) >= 2:
        return candidates[1]

    stripped = re.sub(r"\b(?:the|one|please|i|mean|customer|from|in)\b", " ", norm)
    tokens = [tok for tok in stripped.split() if tok]
    if not tokens:
        return None

    matched: list[dict[str, Any]] = []
    for candidate in candidates:
        haystack = _normalize_selection_text(
            f"{candidate.get('name', '')} {candidate.get('locality', '')}"
        )
        if all(tok in haystack for tok in tokens):
            matched.append(candidate)
    return matched[0] if len(matched) == 1 else None


def resolve_conversational_followup(
    text: str,
    *,
    active_product: dict[str, Any] | None = None,
    pending_product_candidates: list[dict[str, Any]] | None = None,
    active_customer: dict[str, Any] | None = None,
    pending_customer_candidates: list[dict[str, Any]] | None = None,
    active_topic: str | None = None,
) -> RouteDecision | None:
    """Resolve session-scoped follow-ups deterministically without calling an LLM."""
    normalized = " ".join(text.strip().lower().split())
    stripped = re.sub(r"[?!.,।]+", "", normalized).strip()
    if not stripped or stripped in _STOP_WORDS or stripped in _HELP_WORDS:
        return None

    # 1. Pending product clarification selection (e.g. "The 1 litre one.", "5 litre", "first one")
    if pending_product_candidates:
        selected_product = _match_pending_product_candidate(text, pending_product_candidates)
        if selected_product is not None:
            return RouteDecision(
                intent=Intent.PRICE_HISTORY,
                slots={
                    "raw": text,
                    "query": str(selected_product["name"]),
                    "selected_product_id": str(selected_product["product_id"]),
                    "attribute": "price",
                },
                source="context",
            )

    # 2. Pending customer clarification selection (e.g. "Anna Nagar", "Ramesh Babu", "first one")
    if pending_customer_candidates and not any(word in normalized for word in _PRODUCT_KEYWORDS):
        selected_customer = _match_pending_customer_candidate(text, pending_customer_candidates)
        if selected_customer is not None:
            return RouteDecision(
                intent=Intent.CUSTOMER_BALANCE,
                slots={
                    "customer_id": str(selected_customer["id"]),
                    "name": str(selected_customer["name"]),
                },
                source="context",
            )

    # 3. Attribute follow-up on the active product ("And its price?", "What is its brand?", "Tell me the pack size.", "What about this one?")
    has_brand_or_pack = any(w in normalized for w in _BRAND_KEYWORDS) or any(
        w in normalized for w in _PACK_SIZE_KEYWORDS
    )
    has_pronoun_ref = bool(_PRONOUN_REF_RE.search(normalized)) or stripped in {
        "brand", "pack size", "size", "price", "rate", "mrp", "how much", "what is the price",
        "and the price", "and the brand", "what about this", "what about this one",
        "இதோட விலை", "இதோட விலை என்ன", "இதன் பிராண்ட் என்ன",
        "इसका दाम", "इसका दाम कितना है", "इसका रेट क्या है", "इसका ब्रांड क्या है", "इसका पैक साइज क्या है",
    }
    product_query_candidate = _extract_product_query(text)
    if (has_brand_or_pack and (has_pronoun_ref or not product_query_candidate or product_query_candidate in {"its", "it", "this", "that", "this one", "that one", "and its", "and", "इसका", "इसकी", "இதன்", "இதோட"})) or (
        has_pronoun_ref and (any(w in normalized for w in _PRODUCT_KEYWORDS) or "how much" in normalized or "what about this" in normalized)
    ):
        attr = _detect_product_attribute(normalized)
        if active_product is not None:
            return RouteDecision(
                intent=Intent.PRICE_HISTORY,
                slots={
                    "raw": text,
                    "query": str(active_product["name"]),
                    "use_active_product": True,
                    "attribute": attr,
                },
                source="context",
            )
        return RouteDecision(
            intent=Intent.PRICE_HISTORY,
            slots={"raw": text, "query": "", "attribute": attr},
            source="context",
        )

    # 4. Topic-continuation follow-up ("What about Amul milk?", "What about Amul?", "How about Lakshmi?", "And Fortune oil?")
    topic_match = re.match(
        r"^(?:what about|how about|and what about|and how about|and)\s+(.+)$",
        stripped,
        flags=re.IGNORECASE,
    )
    if topic_match:
        target = topic_match.group(1).strip()
        if target and not any(w in target for w in ("this one", "that one", "its ", "it")):
            if active_topic == "customer" and not any(
                w in target for w in ("milk", "oil", "butter", "atta", "rice", "dal", "soap", "tea", "coffee", "salt", "ml", "litre", "liter", "kg", "amul", "aavin", "fortune", "surf")
            ):
                return RouteDecision(
                    intent=Intent.CUSTOMER_BALANCE,
                    slots={"name": target},
                    source="context",
                )
            if active_topic == "product" or active_product is not None or any(
                w in target for w in ("milk", "oil", "butter", "atta", "rice", "dal", "soap", "tea", "coffee", "salt", "ml", "litre", "liter", "kg", "amul", "aavin", "fortune", "surf")
            ):
                return RouteDecision(
                    intent=Intent.PRICE_HISTORY,
                    slots={"raw": text, "query": target, "attribute": "price"},
                    source="context",
                )

    return None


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

    if any(word in normalized for word in _PRODUCT_KEYWORDS):
        return RouteDecision(
            intent=Intent.PRICE_HISTORY,
            slots={
                "raw": text,
                "query": _extract_product_query(text),
                "attribute": _detect_product_attribute(normalized),
            },
        )

    if (
        re.search(r"\bhow much (?:is|does|for)\b", normalized)
        and not any(word in normalized for word in _BALANCE_KEYWORDS)
    ):
        return RouteDecision(
            intent=Intent.PRICE_HISTORY,
            slots={"raw": text, "query": _extract_product_query(text), "attribute": "price"},
        )

    if any(word in normalized for word in _BRAND_KEYWORDS) or any(
        word in normalized for word in _PACK_SIZE_KEYWORDS
    ):
        query = _extract_product_query(text)
        if query:
            return RouteDecision(
                intent=Intent.PRICE_HISTORY,
                slots={
                    "raw": text,
                    "query": query,
                    "attribute": _detect_product_attribute(normalized),
                },
            )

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
        name = _extract_customer_name(text)
        return RouteDecision(intent=Intent.CUSTOMER_BALANCE, slots={"name": name})

    if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", normalized) for w in _REJECT_WORDS):
        if re.search(r"\d+", normalized):
            return RouteDecision(intent=Intent.CORRECT, slots={"raw": text})
        return RouteDecision(intent=Intent.REJECT, slots={})

    if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", normalized) for w in _CONFIRM_WORDS):
        return RouteDecision(intent=Intent.CONFIRM, slots={})

    return RouteDecision(intent=Intent.HELP, slots={"unmatched": text})

