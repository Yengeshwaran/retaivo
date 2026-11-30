"""Deterministic Indic-to-Latin transliteration and phonetic folding for customer lookup.

Covers Devanagari (Hindi), Tamil, Telugu, and Kannada Unicode scripts with zero
external dependencies so spoken/typed Indic customer names resolve cleanly
against Latin-script shop records while preserving ambiguity and tenant isolation.
"""

import re
import unicodedata

_INDIC_BLOCK_RE = re.compile(r"[\u0900-\u097f\u0b80-\u0bff\u0c00-\u0c7f\u0c80-\u0cff]")

# Special multi-codepoint conjuncts (e.g. ksh = k + virama + ss)
_CONJUNCTS: tuple[tuple[str, str], ...] = (
    # Devanagari
    ("\u0915\u094d\u0937", "ksh"),  # क्ष
    ("\u091c\u094d\u091e", "gya"),  # ज्ञ
    # Tamil
    ("\u0b95\u0bcd\u0bb7", "ksh"),  # க்ஷ
    ("\u0b9f\u0bcd\u0b9a", "ksh"),  # ட்ச (e.g. லட்சுமி -> lakshmi)
    # Telugu
    ("\u0c15\u0c4d\u0c37", "ksh"),  # క్ష
    # Kannada
    ("\u0c95\u0ccd\u0cb7", "ksh"),  # ಕ್ಷ
)

_VIRAMAS = frozenset({"\u094d", "\u0bcd", "\u0c4d", "\u0ccd"})

_VOWELS: dict[str, str] = {
    # Devanagari
    "अ": "a", "आ": "aa", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    # Tamil
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "i", "உ": "u", "ஊ": "u",
    "எ": "e", "ஏ": "e", "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au",
    # Telugu
    "అ": "a", "ఆ": "aa", "ఇ": "i", "ఈ": "i", "ఉ": "u", "ఊ": "u", "ఋ": "ri",
    "ఎ": "e", "ఏ": "e", "ఐ": "ai", "ఒ": "o", "ఓ": "o", "ఔ": "au",
    # Kannada
    "ಅ": "a", "ಆ": "aa", "ಇ": "i", "ಈ": "i", "ಉ": "u", "ಊ": "u", "ಋ": "ri",
    "ಎ": "e", "ಏ": "e", "ಐ": "ai", "ಒ": "o", "ಓ": "o", "ಔ": "au",
}

_MATRAS: dict[str, str] = {
    # Devanagari
    "\u093e": "a", "\u093f": "i", "\u0940": "i", "\u0941": "u", "\u0942": "u",
    "\u0943": "ri", "\u0947": "e", "\u0948": "ai", "\u094b": "o", "\u094c": "au",
    "\u0945": "e", "\u0949": "o",
    # Tamil
    "\u0bbe": "a", "\u0bbf": "i", "\u0bc0": "i", "\u0bc1": "u", "\u0bc2": "u",
    "\u0bc6": "e", "\u0bc7": "e", "\u0bc8": "ai", "\u0bca": "o", "\u0bcb": "o", "\u0bcc": "au",
    # Telugu
    "\u0c3e": "a", "\u0c3f": "i", "\u0c40": "i", "\u0c41": "u", "\u0c42": "u",
    "\u0c43": "ri", "\u0c46": "e", "\u0c47": "e", "\u0c48": "ai", "\u0c4a": "o", "\u0c4b": "o", "\u0c4c": "au",
    # Kannada
    "\u0cbe": "a", "\u0cbf": "i", "\u0cc0": "i", "\u0cc1": "u", "\u0cc2": "u",
    "\u0cc3": "ri", "\u0cc6": "e", "\u0cc7": "e", "\u0cc8": "ai", "\u0cca": "o", "\u0ccb": "o", "\u0ccc": "au",
}

_CONSONANTS: dict[str, str] = {
    # Devanagari
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
    # Tamil
    "க": "k", "ங": "ng", "ச": "s", "ஜ": "j", "ஞ": "ny",
    "ட": "t", "ண": "n", "த": "t", "ந": "n", "ன": "n",
    "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ற": "r",
    "ல": "l", "ள": "l", "ழ": "zh", "வ": "v",
    "ஶ": "sh", "ஷ": "sh", "ஸ": "s", "ஹ": "h",
    # Telugu
    "క": "k", "ఖ": "kh", "గ": "g", "ఘ": "gh", "ఙ": "ng",
    "చ": "ch", "ఛ": "chh", "జ": "j", "ఝ": "jh", "ఞ": "ny",
    "ట": "t", "ఠ": "th", "డ": "d", "ఢ": "dh", "ణ": "n",
    "త": "t", "థ": "th", "ద": "d", "ధ": "dh", "న": "n",
    "ప": "p", "ఫ": "ph", "బ": "b", "భ": "bh", "మ": "m",
    "య": "y", "ర": "r", "ఱ": "r", "ల": "l", "ళ": "l", "వ": "v",
    "శ": "sh", "ష": "sh", "స": "s", "హ": "h",
    # Kannada
    "ಕ": "k", "ಖ": "kh", "ಗ": "g", "ಘ": "gh", "ಙ": "ng",
    "ಚ": "ch", "ಛ": "chh", "ಜ": "j", "ಝ": "jh", "ಞ": "ny",
    "ಟ": "t", "ಠ": "th", "ಡ": "d", "ಢ": "dh", "ಣ": "n",
    "ತ": "t", "ಥ": "th", "ದ": "d", "ಧ": "dh", "ನ": "n",
    "ಪ": "p", "ಫ": "ph", "ಬ": "b", "ಭ": "bh", "ಮ": "m",
    "ಯ": "y", "ರ": "r", "ಱ": "r", "ಲ": "l", "ಳ": "l", "ವ": "v",
    "ಶ": "sh", "ಷ": "sh", "ಸ": "s", "ಹ": "h",
}

_MODIFIERS: dict[str, str] = {
    "\u0902": "n", "\u0901": "n", "\u0903": "h",  # Devanagari anusvara/candrabindu/visarga
    "\u0b82": "n", "\u0b83": "h",                # Tamil
    "\u0c02": "n", "\u0c01": "n", "\u0c03": "h",  # Telugu
    "\u0c82": "n", "\u0c83": "h",                # Kannada
    "\u093c": "",                                 # Nukta
}


def has_indic_script(text: str) -> bool:
    """Return True if text contains Devanagari, Tamil, Telugu, or Kannada characters."""
    return bool(_INDIC_BLOCK_RE.search(text))


def _is_devanagari_char(ch: str) -> bool:
    return "\u0900" <= ch <= "\u097f"


def transliterate_indic_to_latin(text: str) -> str:
    """Transliterate Devanagari, Tamil, Telugu, and Kannada text into lowercase Latin."""
    normalized = unicodedata.normalize("NFC", text)
    if not has_indic_script(normalized):
        return normalized.lower()

    out: list[str] = []
    i = 0
    length = len(normalized)
    while i < length:
        matched_conjunct = False
        for seq, roman in _CONJUNCTS:
            if normalized.startswith(seq, i):
                i += len(seq)
                if i < length and normalized[i] in _VIRAMAS:
                    out.append(roman)
                    i += 1
                elif i < length and normalized[i] in _MATRAS:
                    out.append(roman + _MATRAS[normalized[i]])
                    i += 1
                else:
                    # Inherent vowel unless word-end in Devanagari
                    at_word_end = i >= length or normalized[i].isspace()
                    out.append(roman if (at_word_end and _is_devanagari_char(seq[0])) else roman + "a")
                matched_conjunct = True
                break
        if matched_conjunct:
            continue

        ch = normalized[i]
        if ch in _CONSONANTS:
            base = _CONSONANTS[ch]
            next_ch = normalized[i + 1] if i + 1 < length else ""
            if next_ch in _VIRAMAS:
                out.append(base)
                i += 2
            elif next_ch in _MATRAS:
                out.append(base + _MATRAS[next_ch])
                i += 2
            else:
                # Devanagari drops inherent schwa at word end (रमेश -> ramesh, कुमार -> kumar)
                at_word_end = (i + 1 >= length) or next_ch.isspace()
                out.append(base if (at_word_end and _is_devanagari_char(ch)) else base + "a")
                i += 1
        elif ch in _VOWELS:
            out.append(_VOWELS[ch])
            i += 1
        elif ch in _MODIFIERS:
            out.append(_MODIFIERS[ch])
            i += 1
        elif ch in _VIRAMAS or ch in _MATRAS:
            i += 1
        else:
            out.append(ch.lower())
            i += 1

    return " ".join("".join(out).split())


def phonetic_fold(latin: str) -> str:
    """Fold voicing and vowel-length differences common across Indic-to-Latin orthographies."""
    s = latin.lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    # Normalize common Indic phonetic equivalences (e.g. Tamil ப=p/b, க=k/g, த=t/d, ச=s/ch)
    s = s.replace("ph", "p").replace("bh", "p").replace("kh", "k").replace("gh", "k")
    s = s.replace("th", "t").replace("dh", "t").replace("chh", "s").replace("ch", "s")
    s = s.replace("sh", "s").replace("zh", "l").replace("w", "v")
    s = s.translate(str.maketrans({"b": "p", "d": "t", "g": "k", "z": "s", "q": "k"}))
    # Collapse repeated characters (e.g. baabu -> papu, ramesh -> rames)
    s = re.sub(r"(.)\1+", r"\1", s)
    return " ".join(s.split())
