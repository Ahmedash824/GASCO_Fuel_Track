"""Receipt field extraction from OCR lines (no engine involved). All receipts are made up."""

from decimal import Decimal

import pytest

from app.ocr.normalise import digits, normalise, numbers
from app.ocr.receipt import extract_odometer, extract_receipt
from app.ocr.types import OcrLine


def lines(*texts: str, conf: float = 0.9) -> list[OcrLine]:
    return [OcrLine(t, conf, (0, i * 30, 300, i * 30 + 20)) for i, t in enumerate(texts)]


def values(*texts: str) -> dict[str, str]:
    return {k: v.value for k, v in extract_receipt(lines(*texts)).fields.items()}


# ----------------------------------------------------------------------------- normalise


def test_arabic_indic_digits_and_separators() -> None:
    assert digits("٤٠٫٥٠") == "40.50"
    assert digits("۱۲۳٬۴۵۶") == "123,456"
    # Arabic comma read for the decimal separator (PaddleOCR, benchmark finding).
    assert digits("٦٨،٨٣لتر") == "68,83لتر"
    assert numbers(digits("الكمية ٦٨،٨٣لتر")) == [Decimal("68.83")]
    assert digits("شكرا، مع السلامة") == "شكرا، مع السلامة"  # punctuation is kept


def test_letter_variants_unified() -> None:
    assert normalise("الإجمالـــى") == normalise("الاجمالي") == "الاجمالي"
    assert normalise("الكمّيّة") == "الكميه"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("620.00", [Decimal("620.00")]),
        ("1,234.50", [Decimal("1234.50")]),
        ("40,00", [Decimal("40.00")]),  # decimal comma
        ("1,234", [Decimal("1234")]),  # thousands
        ("40.00 x 15.50", [Decimal("40.00"), Decimal("15.50")]),
        ("no numbers", []),
    ],
)
def test_numbers(text: str, expected: list[Decimal]) -> None:
    assert numbers(text) == expected


# ----------------------------------------------------------------------------- receipts


def test_arabic_receipt() -> None:
    got = values(
        "محطة وطنية - فرع التجمع",
        "رقم الإيصال: 004512",
        "التاريخ 30/11/2026  14:35",
        "المنتج: بنزين 92",
        "الكمية: 40.00 لتر",
        "سعر اللتر: 15.50",
        "الإجمالي: 620.00 ج.م",
    )
    assert got["quantity"] == "40.00"
    assert got["unit_price"] == "15.50"
    assert got["total_amount"] == "620.00"
    assert got["receipt_no"] == "004512"
    assert got["fueled_date"] == "2026-11-30"
    assert got["fueled_time"] == "14:35"
    assert "وطنية" in got["station_name"]


def test_arabic_indic_digit_receipt() -> None:
    got = values("الكمية ٣٥٫٢٠ لتر", "السعر ١٧٫٢٥", "الاجمالى ٦٠٧٫٢٢", "رقم الفاتورة ٨٨١٢٣")
    assert (got["quantity"], got["unit_price"], got["total_amount"]) == ("35.20", "17.25", "607.22")
    assert got["receipt_no"] == "88123"


def test_english_receipt_values_on_next_line() -> None:
    got = values(
        "RECEIPT NO", "A-77120", "VOLUME (L)", "52.10", "PRICE/L", "13.75", "TOTAL", "716.38"
    )
    assert got["quantity"] == "52.10"
    assert got["unit_price"] == "13.75"
    assert got["total_amount"] == "716.38"
    assert got["receipt_no"] == "A-77120"


def test_consistent_triple_raises_confidence() -> None:
    ex = extract_receipt(lines("Qty 40.00", "Price 15.50", "Total 620.00", conf=0.7)).fields
    assert all(ex[k].confidence >= 0.95 for k in ("quantity", "unit_price", "total_amount"))


def test_inconsistent_triple_lowers_confidence() -> None:
    ex = extract_receipt(lines("Qty 40.00", "Price 15.50", "Total 820.00")).fields
    assert all(ex[k].confidence < 0.6 for k in ("quantity", "unit_price", "total_amount"))


def test_truncated_total_is_not_confirmed_by_the_other_two() -> None:
    # Benchmark finding: "709" read for 709.75 (decimals lost) must not be raised to
    # "confident" because 40 x 17.74 is within 1 % of it.
    ex = extract_receipt(lines("Qty 40.00", "Price 17.74", "Total 709", conf=0.95)).fields
    assert ex["total_amount"].confidence < 0.85  # shown as "check"
    assert ex["quantity"].confidence == ex["unit_price"].confidence == 0.95  # not raised
    # Same with a small error that rounding alone could explain (1131 for 1131.26).
    ex = extract_receipt(lines("Qty 65.58", "Price 17.25", "Total 1131", conf=0.95)).fields
    assert ex["total_amount"].confidence < 0.85
    # A whole number that is NOT the predicted value's whole part is left as read.
    ex = extract_receipt(lines("Qty 40.00", "Price 17.74", "Total 750", conf=0.95)).fields
    assert ex["total_amount"].value == "750"
    assert ex["total_amount"].source == "ocr"
    assert ex["total_amount"].confidence < 0.85


@pytest.mark.parametrize(
    ("texts", "field", "repaired"),
    [
        # Arabic decimal separator dropped: "238.91" read as "23891".
        (("الكمية ١٣٫٨٥", "السعر ١٧٫٢٥", "الاجمالي ٢٣٨٩١"), "total_amount", "238.91"),
        # Decimals lost: "709.60" read as "709".
        (("Qty 40.00", "Price 17.74", "Total 709"), "total_amount", "709.60"),
        # Same for the quantity: 1131.26 / 17.25 = 65.58.
        (("Qty 6558", "Price 17.25", "Total 1131.26"), "quantity", "65.58"),
    ],
)
def test_lost_decimals_are_repaired_but_marked_for_checking(
    texts: tuple[str, ...], field: str, repaired: str
) -> None:
    ex = extract_receipt(lines(*texts, conf=0.95)).fields
    assert ex[field].value == repaired
    assert ex[field].source == "derived"  # never "confident", never compared by the rule
    assert ex[field].confidence <= 0.8


def test_two_values_without_decimals_are_not_repaired() -> None:
    ex = extract_receipt(lines("Qty 40", "Price 17.74", "Total 709", conf=0.95)).fields
    assert ex["total_amount"].value == "709"
    assert ex["quantity"].value == "40"


def test_price_rounding_still_counts_as_consistent() -> None:
    # 52.10 L x 13.749 = 716.32; the receipt prints the price rounded to 13.75.
    ex = extract_receipt(lines("Qty 52.10", "Price 13.75", "Total 716.32", conf=0.7)).fields
    assert ex["total_amount"].confidence >= 0.95


def test_missing_price_is_derived() -> None:
    ex = extract_receipt(lines("الكمية 40.00", "الإجمالي 620.00")).fields
    assert ex["unit_price"].value == "15.500"
    assert ex["unit_price"].source == "derived"
    assert ex["unit_price"].confidence <= 0.8


def test_missing_total_is_derived() -> None:
    ex = extract_receipt(lines("Qty 40.00", "Price 15.50")).fields
    assert ex["total_amount"].value == "620.00"
    assert ex["total_amount"].source == "derived"


def test_vat_and_cash_lines_are_not_the_total() -> None:
    got = values(
        "Qty 40.00",
        "Price 15.50",
        "VAT 14% 86.80",
        "Cash paid 700.00",
        "Change 80.00",
        "Total 620.00",
    )
    assert got["total_amount"] == "620.00"


def test_dates_and_times_are_not_amounts() -> None:
    got = values("Total 30/11/2026 14:35 620.00")
    assert got["total_amount"] == "620.00"


def test_implausible_values_are_not_proposed() -> None:
    got = values("Pump 7", "Price 9999.00", "Qty 0.01")
    assert "unit_price" not in got
    assert "quantity" not in got


def test_price_line_with_litre_word_is_not_the_quantity() -> None:
    got = values("سعر اللتر 15.50", "عدد اللترات 40.00", "الإجمالي 620.00")
    assert got["unit_price"] == "15.50"
    assert got["quantity"] == "40.00"


def test_iso_date_and_two_digit_year() -> None:
    assert values("Date 2026-11-30")["fueled_date"] == "2026-11-30"
    assert values("Date 30.11.26")["fueled_date"] == "2026-11-30"
    assert "fueled_date" not in values("Date 31/02/2026")  # impossible date


def test_empty_and_noise() -> None:
    assert extract_receipt([]).fields == {}
    assert "total_amount" not in values("شكرا لزيارتكم", "Thank you")


def test_json_shape() -> None:
    out = extract_receipt(lines("Total 620.00")).as_json()
    assert out["total_amount"] == {"value": "620.00", "confidence": 0.9, "source": "ocr", "line": 0}


# ----------------------------------------------------------------------------- odometer


def test_odometer_picks_largest_digits() -> None:
    read = [
        OcrLine("12", 0.9, (0, 0, 20, 10)),  # trip
        OcrLine("1 2 4 5 6 7", 0.8, (0, 20, 200, 80)),  # big digits, spaced
        OcrLine("2023", 0.95, (0, 90, 40, 100)),  # small print
    ]
    assert extract_odometer(read).fields["odometer_km"].value == "124567"


def test_odometer_nothing_found() -> None:
    assert extract_odometer(lines("km", "trip")).fields == {}
