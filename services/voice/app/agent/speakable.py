"""Convert numeric rupee amounts and quantities into speakable words (no currency symbols)."""

_ONES = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def int_to_english_words(n: int) -> str:
    """Convert a non-negative integer into English words for TTS."""
    if n < 0:
        return f"minus {int_to_english_words(-n)}"
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, rem = divmod(n, 10)
        return _TENS[tens] if rem == 0 else f"{_TENS[tens]} {_ONES[rem]}"
    if n < 1000:
        hundreds, rem = divmod(n, 100)
        return f"{_ONES[hundreds]} hundred" if rem == 0 else f"{_ONES[hundreds]} hundred {int_to_english_words(rem)}"
    if n < 100000:
        thousands, rem = divmod(n, 1000)
        head = f"{int_to_english_words(thousands)} thousand"
        return head if rem == 0 else f"{head} {int_to_english_words(rem)}"
    return str(n)


def format_paise_inr(amount_paise: int) -> str:
    """Format integer paise into exact INR display string without floating point."""
    sign = "-" if amount_paise < 0 else ""
    rupees, paise = divmod(abs(amount_paise), 100)
    if paise == 0:
        return f"{sign}₹{rupees}"
    return f"{sign}₹{rupees}.{paise:02d}"


def rupees_to_speakable(amount_paise: int, language: str = "en-IN") -> str:
    """Convert integer paise to a symbol-free speakable string."""
    rupees = amount_paise // 100
    paise = amount_paise % 100
    if language == "en-IN":
        base = f"{int_to_english_words(rupees)} rupees"
        if paise:
            return f"{base} and {int_to_english_words(paise)} paise"
        return base
    if language == "hi-IN":
        return f"{rupees} रुपये" if paise == 0 else f"{rupees} रुपये {paise} पैसे"
    if language == "ta-IN":
        return f"{rupees} ரூபாய்" if paise == 0 else f"{rupees} ரூபாய் {paise} பைசா"
    if language == "te-IN":
        return f"{rupees} రూపాయలు" if paise == 0 else f"{rupees} రూపాయలు {paise} పైసలు"
    if language == "kn-IN":
        return f"{rupees} ರೂಪಾಯಿ" if paise == 0 else f"{rupees} ರೂಪಾಯಿ {paise} ಪೈಸೆ"
    return f"{int_to_english_words(rupees)} rupees"

