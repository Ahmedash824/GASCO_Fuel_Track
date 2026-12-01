"""Text normalisation for Arabic/English receipts.

Receipts mix Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩), Eastern Arabic-Indic digits (۰۱۲۳۴۵۶۷۸۹),
the Arabic decimal separator (٫) and thousands separator (٬), and letter variants that
OCR engines return inconsistently (أ/إ/آ/ا, ة/ه, ى/ي, tatweel). Keyword matching works on
the normalised form; values keep only ASCII digits and "." as decimal point.
"""

import re
from decimal import Decimal, InvalidOperation

_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬",
    "01234567890123456789.,",
)
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ـ": None})
_DIACRITICS = re.compile("[ً-ْٰ]")
_SPACES = re.compile(r"\s+")
# OCR often reads the Arabic decimal separator as the Arabic comma (U+060C): "68،83".
# Between two digits it becomes "," and numbers() then decides decimal vs thousands.
_ARABIC_COMMA_IN_NUMBER = re.compile(r"(?<=\d)،(?=\d)")


def digits(text: str) -> str:
    """Arabic-Indic digits and separators to ASCII; nothing else changes."""
    return _ARABIC_COMMA_IN_NUMBER.sub(",", text.translate(_DIGITS))


def normalise(text: str) -> str:
    """For keyword matching: ASCII digits, unified Arabic letters, no diacritics,
    lower-case Latin, single spaces."""
    text = _DIACRITICS.sub("", digits(text)).translate(_LETTERS)
    return _SPACES.sub(" ", text).strip().lower()


# A number as printed on a receipt: 1,234.56 / 1234.56 / 620 / 40,00 (comma decimal).
_NUMBER = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d{1,3})?|\d+(?:[.,]\d{1,3})?)(?![\d])")


def numbers(text: str) -> list[Decimal]:
    """All numbers in an (already digit-normalised) text, in order of appearance."""
    out: list[Decimal] = []
    for raw in _NUMBER.findall(text):
        value = raw
        if "," in value and "." in value:
            value = value.replace(",", "")  # 1,234.56
        elif "," in value:
            head, _, tail = value.rpartition(",")
            # "40,00" is a decimal comma; "1,234" is a thousands separator.
            value = f"{head}.{tail}" if len(tail) in (1, 2) else value.replace(",", "")
        try:
            out.append(Decimal(value))
        except InvalidOperation:  # pragma: no cover - the regex only yields valid numbers
            continue
    return out
