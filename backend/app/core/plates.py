"""Vehicle plate normalisation (Egyptian plates: Arabic letters + digits).

The same plate is typed many ways: Arabic-Indic or Latin digits, different alef forms,
spaces or dashes between characters, digits before or after the letters (RTL typing),
invisible direction marks pasted from other systems. Every form is reduced to one
canonical value, stored in vehicles.plate_no (unique), so duplicates are caught.

Canonical form: letters separated by single spaces, then one space, then the digits.
    "أ ب ج ١٢٣٤", "ا-ب-ج 1234", "1234 اﺑﺟ"  ->  "ا ب ج 1234"
Latin letters (e.g. some government/temporary plates) are upper-cased and kept as Latin;
mixing Arabic and Latin letters in one plate is rejected as a likely typing error.
"""

import re
import unicodedata

# Arabic-Indic (U+0660..) and Eastern Arabic-Indic / Persian (U+06F0..) digits.
_DIGITS = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")})

# Letter variants that appear on, or are typed for, the same plate letter.
_LETTERS = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ي": "ى",
        "ئ": "ى",
        "ة": "ه",
        "ؤ": "و",
    }
)

# Separators and invisible characters dropped entirely.
_DROP = re.compile(
    "[\\s\\-_./|\\\\,ـ"  # whitespace, punctuation, tatweel
    "ً-ٰٟ"  # Arabic diacritics
    "​-‏‪-‮⁦-⁩﻿]"  # zero-width & bidi controls
)

_ARABIC_LETTER = re.compile("[ء-ي]")
_LATIN_LETTER = re.compile("[A-Z]")

MAX_LETTERS = 4
MAX_DIGITS = 8


class PlateError(ValueError):
    """Raised with a stable code: empty, invalid_characters, mixed_scripts,
    no_digits, too_many_letters, too_many_digits."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def normalise_plate(raw: str) -> str:
    # NFKC folds Arabic presentation forms (e.g. "ﺑ") to the base letters.
    text = unicodedata.normalize("NFKC", raw).translate(_DIGITS).translate(_LETTERS)
    text = _DROP.sub("", text).upper()
    if not text:
        raise PlateError("empty")

    letters: list[str] = []
    digits: list[str] = []
    for ch in text:
        if ch.isascii() and ch.isdigit():
            digits.append(ch)
        elif _ARABIC_LETTER.fullmatch(ch) or _LATIN_LETTER.fullmatch(ch):
            letters.append(ch)
        else:
            raise PlateError("invalid_characters")

    has_arabic = any(_ARABIC_LETTER.fullmatch(c) for c in letters)
    has_latin = any(_LATIN_LETTER.fullmatch(c) for c in letters)
    if has_arabic and has_latin:
        raise PlateError("mixed_scripts")
    if not digits:
        raise PlateError("no_digits")
    if len(letters) > MAX_LETTERS:
        raise PlateError("too_many_letters")
    if len(digits) > MAX_DIGITS:
        raise PlateError("too_many_digits")

    number = "".join(digits)
    if not letters:
        return number
    letter_part = " ".join(letters) if has_arabic else "".join(letters)
    return f"{letter_part} {number}"


def normalise_digits(raw: str) -> str:
    """Arabic-Indic digits to ASCII (for numbers typed in Arabic in forms/CSV)."""
    return raw.translate(_DIGITS)
