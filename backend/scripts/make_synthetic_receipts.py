"""Generate SYNTHETIC fuel receipts with known values, for the OCR benchmark harness.

    python -m scripts.make_synthetic_receipts OUT_DIR [--count 30] [--seed 7]

Writes OUT_DIR/<name>.jpg and OUT_DIR/labels.csv (file, quantity, unit_price,
total_amount, receipt_no, fueled_date). Every value, station and layout is made up.

These receipts test the pipeline (engines, parser, scoring) and catch regressions. They are
NOT evidence of accuracy on real GASCO receipts: real thermal paper, fonts, folds and
handwriting differ. The engine decision is made on real receipts (docs/OCR_EVALUATION.md).
Needs an Arabic-capable font and Pillow with raqm (the worker-dev image has both).
"""

import argparse
import csv
import random
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, features

FONT_PATHS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)
STATIONS = ("محطة النخيل للوقود", "محطة الواحة", "Al Salam Fuel Station", "محطة طريق السويس")
PRICES = {"diesel": Decimal("15.50"), "gasoline92": Decimal("17.25"), "cng": Decimal("7.00")}
ARABIC_DIGITS = str.maketrans("0123456789.", "٠١٢٣٤٥٦٧٨٩٫")

LAYOUTS = ("arabic", "english", "mixed", "arabic_next_line")
QUALITIES = ("clean", "photo", "faded")


@dataclass
class Receipt:
    name: str
    quantity: str
    unit_price: str
    total_amount: str
    receipt_no: str
    fueled_date: str
    lines: list[str]
    digits: str


def _q(value: Decimal, places: str) -> str:
    return str(value.quantize(Decimal(places), rounding=ROUND_HALF_UP))


def make_receipt(i: int, rng: random.Random) -> Receipt:
    layout = LAYOUTS[i % len(LAYOUTS)]
    fuel = rng.choice(list(PRICES))
    price = PRICES[fuel]
    qty = Decimal(rng.randint(150, 7000)) / 100
    total = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    receipt_no = str(rng.randint(1000, 999999))
    day = date(2026, 6, 1) + timedelta(days=rng.randint(0, 180))
    hhmm = f"{rng.randint(5, 22):02d}:{rng.randint(0, 59):02d}"
    station = rng.choice(STATIONS)
    # Independent of image quality (an earlier version tied both to the index, which made
    # the "clean" results look worst: they were all the Arabic-Indic ones).
    arabic_digits = layout.startswith("arabic") and rng.random() < 0.5

    def n(text: str) -> str:
        return text.translate(ARABIC_DIGITS) if arabic_digits else text

    q, p, t = _q(qty, "0.01"), _q(price, "0.01"), _q(total, "0.01")
    d = day.strftime("%d/%m/%Y")
    if layout == "arabic":
        lines = [
            station,
            "فاتورة وقود",
            f"رقم الإيصال: {n(receipt_no)}",
            f"التاريخ: {n(d)}  {n(hhmm)}",
            f"المضخة: {n(str(rng.randint(1, 12)))}",
            f"الكمية: {n(q)} لتر",
            f"سعر اللتر: {n(p)}",
            f"الإجمالي: {n(t)} ج.م",
            "شكرا لزيارتكم",
        ]
    elif layout == "english":
        lines = [
            station,
            "FUEL RECEIPT",
            f"Receipt No: {receipt_no}",
            f"Date: {d} {hhmm}",
            f"Pump: {rng.randint(1, 12)}",
            f"Volume (L): {q}",
            f"Price/L: {p}",
            f"TOTAL EGP: {t}",
            "THANK YOU",
        ]
    elif layout == "mixed":
        lines = [
            station,
            f"Invoice # {receipt_no}",
            f"{d} {hhmm}",
            f"Qty {q} لتر",
            f"Price {p}",
            "VAT 0.00",
            f"الإجمالي {t}",
            f"Cash paid {_q(total + 50, '0.01')}",
        ]
    else:  # labels on one line, values on the next
        lines = [
            station,
            "رقم الإيصال",
            n(receipt_no),
            "التاريخ",
            n(d),
            "الكمية",
            n(q),
            "السعر",
            n(p),
            "الإجمالي",
            n(t),
        ]
    return Receipt(
        f"synthetic-{i:03d}-{layout}",
        q,
        p,
        t,
        receipt_no,
        day.isoformat(),
        lines,
        "arabic-indic" if arabic_digits else "western",
    )


def render(receipt: Receipt, quality: str, rng: random.Random, font_path: str) -> Image.Image:
    font = ImageFont.truetype(font_path, 30)
    width, line_h = 640, 48
    img = Image.new("L", (width, line_h * (len(receipt.lines) + 2)), 250)
    draw = ImageDraw.Draw(img)
    for row, text in enumerate(receipt.lines, start=1):
        arabic = any("؀" <= ch <= "ۿ" for ch in text)
        direction, language = ("rtl", "ar") if arabic else (None, None)
        box = draw.textbbox((0, 0), text, font=font, direction=direction, language=language)
        x = width - 20 - (box[2] - box[0]) if arabic else 20
        draw.text(
            (x, row * line_h), text, font=font, fill=20, direction=direction, language=language
        )
    if quality == "faded":  # old thermal paper: low contrast, a little blur
        img = ImageEnhance.Contrast(img).enhance(0.35).filter(ImageFilter.GaussianBlur(0.8))
    elif quality == "photo":  # phone photo: on a table, slightly rotated, uneven light
        canvas = Image.new("L", (img.width + 200, img.height + 200), 90)
        canvas.paste(img, (100, 100))
        img = canvas.rotate(rng.uniform(-4, 4), resample=Image.Resampling.BICUBIC, fillcolor=90)
        shade = Image.linear_gradient("L").resize(img.size).point(lambda v: 255 - v // 4)
        img = Image.composite(img, shade, Image.new("L", img.size, 200))
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.0)))
    return img.convert("RGB")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    if not features.check("raqm"):
        print("Pillow without raqm: Arabic would be drawn unshaped", file=sys.stderr)
        return 1
    font_path = next((p for p in FONT_PATHS if Path(p).is_file()), None)
    if font_path is None:
        print("no Arabic-capable font found (install fonts-dejavu-core)", file=sys.stderr)
        return 1
    rng = random.Random(args.seed)  # noqa: S311 - test data, not security
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "file",
                "quality",
                "digits",
                "quantity",
                "unit_price",
                "total_amount",
                "receipt_no",
                "fueled_date",
            ]
        )
        for i in range(args.count):
            receipt = make_receipt(i, rng)
            quality = QUALITIES[(i // len(LAYOUTS)) % len(QUALITIES)]
            name = f"{receipt.name}-{quality}.jpg"
            render(receipt, quality, rng, font_path).save(args.out / name, "JPEG", quality=85)
            writer.writerow(
                [
                    name,
                    quality,
                    receipt.digits,
                    receipt.quantity,
                    receipt.unit_price,
                    receipt.total_amount,
                    receipt.receipt_no,
                    receipt.fueled_date,
                ]
            )
    print(f"{args.count} synthetic receipts written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
