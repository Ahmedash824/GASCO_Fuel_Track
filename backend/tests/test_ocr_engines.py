"""OCR engines. The pure helpers run everywhere; the real engines only where installed
(the worker image: `docker compose run --rm worker pytest tests/test_ocr_engines.py`)."""

import csv
import importlib.util
import io
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image

from app.ocr.engines import get_engine, merge_into_lines, prepare
from app.ocr.receipt import extract_receipt
from app.ocr.tesseract import parse_tsv
from app.ocr.types import OcrLine

SYNTHETIC = Path(__file__).parent / "fixtures" / "ocr" / "synthetic"
HAS_TESSERACT = shutil.which("tesseract") is not None
HAS_PADDLE = importlib.util.find_spec("paddleocr") is not None


def _png(size: tuple[int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "PNG")
    return buf.getvalue()


def test_prepare_bounds_size_and_greyscales() -> None:
    assert max(prepare(_png((4000, 3000))).size) == 2000
    assert max(prepare(_png((600, 400))).size) == 1200  # small photos are upscaled
    assert prepare(_png((1500, 1000))).size == (1500, 1000)
    assert prepare(_png((1500, 1000))).mode == "L"


def test_merge_boxes_into_lines_right_to_left() -> None:
    boxes = [
        OcrLine("620.00", 0.9, (10, 100, 120, 130)),  # left end of the total line
        OcrLine("الإجمالي", 0.8, (400, 102, 500, 128)),  # right end, same line
        OcrLine("محطة", 0.95, (300, 10, 500, 40)),
    ]
    lines = merge_into_lines(boxes)
    assert [ln.text for ln in lines] == ["محطة", "الإجمالي 620.00"]
    assert lines[1].box == (10, 100, 500, 130)
    assert 0.8 < lines[1].confidence < 0.9
    assert merge_into_lines([]) == []


def test_tesseract_tsv_parsing() -> None:
    columns = "level page_num block_num par_num line_num word_num left top width height conf text"
    header = "\t".join(columns.split())
    rows = [
        "5\t1\t1\t1\t2\t1\t10\t60\t50\t20\t90\tTotal",
        "5\t1\t1\t1\t2\t2\t70\t60\t60\t20\t80\t620.00",
        "5\t1\t1\t1\t1\t1\t10\t10\t80\t20\t95\tReceipt",
        "4\t1\t1\t1\t1\t0\t10\t10\t80\t20\t-1\t",  # layout row
        "5\t1\t1\t1\t3\t1\t10\t90\t50\t20\tbad\tx",  # unparsable
    ]
    lines = parse_tsv("\n".join([header, *rows]))
    assert [ln.text for ln in lines] == ["Receipt", "Total 620.00"]
    assert lines[1].confidence == pytest.approx(0.85)
    assert lines[1].box == (10, 60, 130, 80)


def test_unknown_engine() -> None:
    with pytest.raises(ValueError):
        get_engine("cloud")


def _labelled(name: str) -> dict[str, str]:
    with (SYNTHETIC / "labels.csv").open(encoding="utf-8") as fh:
        return next(r for r in csv.DictReader(fh) if r["file"] == name)


def _first(quality: str, digits: str, layout: str) -> str:
    with (SYNTHETIC / "labels.csv").open(encoding="utf-8") as fh:
        return next(
            r["file"]
            for r in csv.DictReader(fh)
            if r["quality"] == quality and r["digits"] == digits and f"-{layout}-" in r["file"]
        )


@pytest.mark.parametrize(
    "engine_name",
    [
        pytest.param(
            "tesseract", marks=pytest.mark.skipif(not HAS_TESSERACT, reason="no tesseract")
        ),
        pytest.param("paddle", marks=pytest.mark.skipif(not HAS_PADDLE, reason="no paddleocr")),
    ],
)
@pytest.mark.parametrize("layout", ["arabic", "english"])
def test_engine_reads_a_clean_receipt(engine_name: str, layout: str) -> None:
    name = _first("clean", "western", layout)
    label = _labelled(name)
    read = get_engine(engine_name).read((SYNTHETIC / name).read_bytes())
    assert read.engine == engine_name and read.engine_version and read.duration_ms > 0
    fields = extract_receipt(read.lines).fields
    assert Decimal(fields["total_amount"].value) == Decimal(label["total_amount"])
    assert Decimal(fields["quantity"].value) == Decimal(label["quantity"])
