"""Fuel receipt field extraction from OCR text lines.

Fields: quantity, unit_price, total_amount, receipt_no, fueled_date, fueled_time,
station_name. Each comes with a confidence (0..1) built from:

1. the engine's confidence for the line it was read from;
2. where the value was found: on the keyword's own line (x1.0) or the next line (x0.85);
3. consistency: when quantity x unit_price = total_amount up to ROUNDING only (pumps compute
   the total to the piaster), all three are raised to at least 0.95, because three numbers
   rarely agree by accident; when all three were read but disagree, each is lowered (x0.6),
   because at least one is wrong.
4. truncation: pumps print litres, price and total with decimals ("620.00"). A value read
   without any decimals is usually a read that lost them (709 for 709.75, e.g. a dropped
   Arabic decimal separator), so it is capped below the "confident" threshold and never
   confirmed by the consistency check. (Found by the benchmark: a 1 % consistency tolerance
   had raised such a total to 0.95.)

A missing one of the three is derived from the other two when they are consistent with
plausible ranges (source "derived", confidence capped at 0.8).

Plausibility limits keep obviously wrong reads out (a pump number is not a price).
They are wide on purpose: they reject nonsense, not unusual-but-real fills.
"""

import re
from collections.abc import Iterable
from datetime import date, time
from decimal import ROUND_HALF_UP, Decimal

from app.ocr.normalise import digits, normalise, numbers
from app.ocr.types import Extraction, FieldValue, OcrLine

# Keywords, in normalised form (see normalise.normalise). Order does not matter.
KEYWORDS: dict[str, tuple[str, ...]] = {
    "quantity": (
        "الكميه",
        "كميه",
        "لتر",
        "لترات",
        "حجم",
        "م3",
        "متر مكعب",
        "qty",
        "quantity",
        "volume",
        "litre",
        "liter",
        "ltr",
        "vol",
    ),
    "unit_price": (
        "السعر",
        "سعر اللتر",
        "سعر الوحده",
        "سعر",
        "price",
        "unit price",
        "rate",
        "ppu",
        "/l",
    ),
    "total_amount": (
        "الاجمالي",
        "اجمالي",
        "المبلغ",
        "الاجمالى",
        "المطلوب",
        "الصافي",
        "قيمه",
        "total",
        "amount",
        "sale",
        "net",
        "due",
        "sum",
    ),
    "receipt_no": (
        "رقم الايصال",
        "رقم الفاتوره",
        "ايصال رقم",
        "فاتوره رقم",
        "رقم العمليه",
        "ايصال",
        "receipt",
        "invoice",
        "inv",
        "trans",
        "txn",
        "bill",
        "ticket",
        "ref",
    ),
    "station_name": ("محطه", "محطة", "station"),
}

# Lines with these words are never read for that field: tax, discounts, cash tendered and
# change are amounts too, but not the fill's total.
EXCLUDE: dict[str, tuple[str, ...]] = {
    "total_amount": (
        "ضريبه",
        "مضافه",
        "خصم",
        "الباقي",
        "المدفوع",
        "مدفوع",
        "نقدي",
        "كاش",
        "vat",
        "tax",
        "discount",
        "change",
        "paid",
        "cash",
        "tendered",
    ),
    "unit_price": ("ضريبه", "vat", "tax"),
    "quantity": (),
}

# Wide plausibility ranges (pilot: cars, trucks, CNG). Values outside are not proposed.
RANGES = {
    "quantity": (Decimal("0.5"), Decimal("600")),
    "unit_price": (Decimal("1"), Decimal("100")),
    "total_amount": (Decimal("1"), Decimal("60000")),
}

SAME_LINE, NEXT_LINE = Decimal("1.0"), Decimal("0.85")
CONSISTENT_FLOOR, INCONSISTENT_FACTOR, DERIVED_CAP, TRUNCATED_CAP = 0.95, 0.6, 0.8, 0.7

_DATE = re.compile(r"(?<!\d)(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{2,4})(?!\d)")
_TIME = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?(?!\d)")
_TOKEN = re.compile(r"[A-Za-z0-9\-/]+")


def _has(line_norm: str, words: Iterable[str]) -> bool:
    return any(w in line_norm for w in words)


def _in_range(name: str, value: Decimal) -> bool:
    low, high = RANGES[name]
    return low <= value <= high


def _money(value: Decimal, places: str) -> str:
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def _strip_dates_times(text: str) -> str:
    """Dates and times look like numbers; remove them before reading amounts."""
    return _TIME.sub(" ", _DATE.sub(" ", text))


class _Reader:
    def __init__(self, lines: list[OcrLine]) -> None:
        self.lines = lines
        self.norm = [normalise(ln.text) for ln in lines]
        self.ascii = [_strip_dates_times(digits(ln.text)) for ln in lines]

    def keyword_lines(self, name: str) -> list[int]:
        excluded = EXCLUDE.get(name, ())
        return [
            i for i, n in enumerate(self.norm) if _has(n, KEYWORDS[name]) and not _has(n, excluded)
        ]

    def amount(self, name: str, exclude: set[int]) -> FieldValue | None:
        """First plausible number on a keyword line, else on the line after it."""
        for i in self.keyword_lines(name):
            for j, factor in ((i, SAME_LINE), (i + 1, NEXT_LINE)):
                if j >= len(self.lines) or j in exclude:
                    continue
                # On the next line, only accept it if it is not itself another label.
                if j != i and self._is_other_label(j, name):
                    continue
                for value in numbers(self.ascii[j]):
                    if _in_range(name, value):
                        conf = float(Decimal(str(self.lines[j].confidence)) * factor)
                        return FieldValue(str(value), conf, "ocr", j)
        return None

    def _is_other_label(self, j: int, name: str) -> bool:
        return any(
            _has(self.norm[j], words)
            for other, words in KEYWORDS.items()
            if other not in (name, "station_name")
        )


def _receipt_no(r: _Reader) -> FieldValue | None:
    for i in r.keyword_lines("receipt_no"):
        for j, factor in ((i, SAME_LINE), (i + 1, NEXT_LINE)):
            if j >= len(r.lines):
                continue
            text = digits(r.lines[j].text)
            text = _TIME.sub(" ", _DATE.sub(" ", text))
            candidates = [t.strip("-/") for t in _TOKEN.findall(text)]
            candidates = [t for t in candidates if sum(c.isdigit() for c in t) >= 3]
            if candidates:
                best = max(candidates, key=len)
                conf = float(Decimal(str(r.lines[j].confidence)) * factor)
                return FieldValue(best.upper(), conf, "ocr", j)
    return None


def _date_time(r: _Reader) -> tuple[FieldValue | None, FieldValue | None]:
    found_date: FieldValue | None = None
    found_time: FieldValue | None = None
    for i, line in enumerate(r.lines):
        text = digits(line.text)
        if found_date is None:
            for a, b, c in _DATE.findall(text):
                parsed = _parse_date(a, b, c)
                if parsed is not None:
                    found_date = FieldValue(parsed.isoformat(), line.confidence, "ocr", i)
                    break
        if found_time is None:
            m = _TIME.search(text)
            if m:
                t = time(int(m.group(1)), int(m.group(2)))
                found_time = FieldValue(t.strftime("%H:%M"), line.confidence, "ocr", i)
    return found_date, found_time


def _parse_date(a: str, b: str, c: str) -> date | None:
    """Egyptian receipts print day/month/year; some print year-month-day."""
    try:
        if len(a) == 4:
            return date(int(a), int(b), int(c))
        year = int(c) + (2000 if len(c) == 2 else 0)
        return date(year, int(b), int(a))
    except ValueError:
        return None


def _station(r: _Reader) -> FieldValue | None:
    for i in r.keyword_lines("station_name"):
        text = r.lines[i].text.strip()
        if len(text) >= 4:
            return FieldValue(text, r.lines[i].confidence * 0.9, "ocr", i)
    # Otherwise the header: the first line with letters and no amount.
    for i, line in enumerate(r.lines[:3]):
        letters = sum(ch.isalpha() for ch in line.text)
        if letters >= 4 and not numbers(r.ascii[i]):
            return FieldValue(line.text.strip(), line.confidence * 0.6, "ocr", i)
    return None


def _decimals(value: str) -> int:
    return len(value.partition(".")[2])


def _repair_lost_decimals(fields: dict[str, FieldValue]) -> bool:
    """One of the three read without decimals while the other two have them: if the two
    predict a value with the same digits ("23891" for 238.91: separator dropped) or the
    same whole part ("709" for 709.75: decimals lost), propose the predicted value instead.
    It is marked "derived" (confidence capped, always shown as "check", never compared by
    OCR_MISMATCH): the driver confirms it against the receipt. Returns True if repaired.
    """
    names = ("quantity", "unit_price", "total_amount")
    if any(fields.get(n) is None for n in names):
        return False
    whole = [n for n in names if _decimals(fields[n].value) == 0]
    if len(whole) != 1:
        return False
    name = whole[0]
    q, p, t = (Decimal(fields[n].value) for n in names)
    if name == "total_amount":
        expected = q * p
    elif name == "quantity":
        if p == 0:
            return False
        expected = t / p
    else:
        if q == 0:
            return False
        expected = t / q
    predicted = _money(expected, "0.01")
    read = fields[name].value
    if read not in (predicted.replace(".", "").lstrip("0"), predicted.partition(".")[0]):
        return False
    if not _in_range(name, Decimal(predicted)):
        return False
    others = [fields[n].confidence for n in names if n != name]
    fields[name] = FieldValue(predicted, min(*others, DERIVED_CAP), "derived", fields[name].line)
    return True


def _reconcile(fields: dict[str, FieldValue]) -> None:
    if _repair_lost_decimals(fields):
        # The repaired value was computed from the other two, so their agreement proves
        # nothing: leave all confidences as they are.
        return
    for name in ("quantity", "unit_price", "total_amount"):
        fv = fields.get(name)
        if fv is not None and _decimals(fv.value) == 0:
            fields[name] = FieldValue(
                fv.value, min(fv.confidence, TRUNCATED_CAP), fv.source, fv.line
            )
    q, p, t = (fields.get(k) for k in ("quantity", "unit_price", "total_amount"))
    if q and p and t:
        qv, pv, tv = Decimal(q.value), Decimal(p.value), Decimal(t.value)
        # Rounding only: the total to 0.01, plus the price's own printing precision
        # (13.749 printed as 13.75 is off by up to half its last digit per litre).
        price_step = Decimal(1).scaleb(-max(_decimals(p.value), 1)) / 2
        tolerance = Decimal("0.05") + qv * price_step
        truncated = any(_decimals(fv.value) == 0 for fv in (q, p, t))
        if not truncated and abs(qv * pv - tv) <= tolerance:
            for name in ("quantity", "unit_price", "total_amount"):
                fv = fields[name]
                fields[name] = FieldValue(
                    fv.value, max(fv.confidence, CONSISTENT_FLOOR), fv.source, fv.line
                )
        else:
            for name in ("quantity", "unit_price", "total_amount"):
                fv = fields[name]
                fields[name] = FieldValue(
                    fv.value, fv.confidence * INCONSISTENT_FACTOR, fv.source, fv.line
                )
        return
    # Derive the missing one of the three.
    if q and p and not t:
        value = Decimal(q.value) * Decimal(p.value)
        if _in_range("total_amount", value):
            conf = min(q.confidence, p.confidence, DERIVED_CAP)
            fields["total_amount"] = FieldValue(_money(value, "0.01"), conf, "derived")
    elif q and t and not p and Decimal(q.value) > 0:
        value = Decimal(t.value) / Decimal(q.value)
        if _in_range("unit_price", value):
            conf = min(q.confidence, t.confidence, DERIVED_CAP)
            fields["unit_price"] = FieldValue(_money(value, "0.001"), conf, "derived")
    elif p and t and not q and Decimal(p.value) > 0:
        value = Decimal(t.value) / Decimal(p.value)
        if _in_range("quantity", value):
            conf = min(p.confidence, t.confidence, DERIVED_CAP)
            fields["quantity"] = FieldValue(_money(value, "0.01"), conf, "derived")


def extract_receipt(lines: list[OcrLine]) -> Extraction:
    r = _Reader(lines)
    fields: dict[str, FieldValue] = {}
    used: set[int] = set()
    # Total first: "total" lines are the most distinctive; then price, then quantity
    # ("لتر" also appears in "سعر اللتر", so quantity must not reuse the price line).
    for name in ("total_amount", "unit_price", "quantity"):
        fv = r.amount(name, exclude=set())
        if fv is not None and fv.line in used:
            fv = r.amount(name, exclude=used)
        if fv is not None:
            fields[name] = fv
            if fv.line is not None:
                used.add(fv.line)
    _reconcile(fields)

    receipt_no = _receipt_no(r)
    if receipt_no:
        fields["receipt_no"] = receipt_no
    d, t = _date_time(r)
    if d:
        fields["fueled_date"] = d
    if t:
        fields["fueled_time"] = t
    station = _station(r)
    if station:
        fields["station_name"] = station
    return Extraction(fields)


def extract_odometer(lines: list[OcrLine]) -> Extraction:
    """Odometer photos: the reading is usually the largest run of 4-7 digits. Evaluated
    separately (PROJECT_PLAN Phase 7); not used for pre-fill until measured on real photos."""
    best: tuple[int, float, str, int] | None = None
    for i, line in enumerate(lines):
        for run in re.findall(r"\d{4,7}", digits(line.text).replace(" ", "")):
            key = (line.height, line.confidence, run, i)
            if best is None or key[:2] > best[:2]:
                best = key
    if best is None:
        return Extraction()
    return Extraction({"odometer_km": FieldValue(str(int(best[2])), best[1], "ocr", best[3])})
