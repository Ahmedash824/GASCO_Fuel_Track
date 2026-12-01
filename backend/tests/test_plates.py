import pytest

from app.core.plates import PlateError, normalise_digits, normalise_plate


@pytest.mark.parametrize(
    "raw",
    [
        "ا ب ج 1234",
        "أ ب ج ١٢٣٤",  # hamza alef + Arabic-Indic digits
        "إ-ب-ج 1234",
        "ا ب ج۱۲۳۴",  # Persian digits, no space
        "1234 ا ب ج",  # digits typed first (RTL entry)
        "‏ا ب ج‎ 1234",  # bidi marks pasted from another system
        "ابـج 1234",  # tatweel
        "اﺑﺟ 1234",  # Arabic presentation forms
        "  ا.ب.ج / 1234  ",
    ],
)
def test_arabic_variants_normalise_to_one_form(raw: str) -> None:
    assert normalise_plate(raw) == "ا ب ج 1234"


def test_letter_variants() -> None:
    assert normalise_plate("ي ة 55") == "ى ه 55"
    assert normalise_plate("ى ه 55") == "ى ه 55"


def test_latin_and_digit_only_plates() -> None:
    assert normalise_plate("abc-123") == "ABC 123"
    assert normalise_plate("demo-1001") == "DEMO 1001"
    assert normalise_plate("٤٥٦٧") == "4567"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "empty"),
        (" - ", "empty"),
        ("ا ب ج", "no_digits"),
        ("ا B 12", "mixed_scripts"),
        ("ا ب ج د ر 12", "too_many_letters"),
        ("123456789", "too_many_digits"),
        ("ا ب ج 12#", "invalid_characters"),
    ],
)
def test_invalid_plates(raw: str, code: str) -> None:
    with pytest.raises(PlateError) as exc:
        normalise_plate(raw)
    assert exc.value.code == code


def test_normalise_digits() -> None:
    assert normalise_digits("٨٠٫٥") == "80٫5"
    assert normalise_digits("12,345") == "12,345"
