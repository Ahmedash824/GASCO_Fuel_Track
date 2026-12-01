"""OCR provider interface, shared image preparation, and the engine registry.

An engine turns image bytes into text lines. Engines are self-hosted (no receipt leaves the
server) and are imported lazily: the API image does not contain them, only the worker.
"""

import io
from typing import Protocol

from PIL import Image, ImageOps

from app.ocr.types import OcrLine, OcrRead

# Long side after downscaling: enough for receipt print, and bounds CPU time per image.
MAX_SIDE = 2000
# Phone photos of a small receipt can be low resolution; engines read small print better
# after upscaling.
MIN_SIDE = 1200


class Engine(Protocol):
    name: str

    def read(self, image: bytes) -> OcrRead: ...


def prepare(image: bytes) -> Image.Image:
    """Upright (EXIF), greyscale, resized and contrast-stretched copy for OCR."""
    img: Image.Image = Image.open(io.BytesIO(image))
    img = ImageOps.exif_transpose(img) or img
    img = img.convert("L")
    long_side = max(img.size)
    if long_side > MAX_SIDE:
        scale = MAX_SIDE / long_side
    elif long_side < MIN_SIDE:
        scale = MIN_SIDE / long_side
    else:
        scale = 1.0
    if scale != 1.0:
        img = img.resize(
            (max(1, round(img.width * scale)), max(1, round(img.height * scale))),
            Image.Resampling.LANCZOS,
        )
    return ImageOps.autocontrast(img, cutoff=1)


def merge_into_lines(boxes: list[OcrLine]) -> list[OcrLine]:
    """Group text boxes into visual lines (vertical centres within half a box height),
    top to bottom; within a line, right to left (Arabic reading order). Confidence is the
    length-weighted mean of the parts."""
    rows: list[list[OcrLine]] = []
    for item in sorted(boxes, key=lambda b: (b.box[1] + b.box[3]) / 2):
        centre = (item.box[1] + item.box[3]) / 2
        if rows:
            last = rows[-1]
            ref = last[0]
            ref_centre = (ref.box[1] + ref.box[3]) / 2
            if abs(centre - ref_centre) <= max(ref.height, item.height, 1) / 2:
                last.append(item)
                continue
        rows.append([item])
    out: list[OcrLine] = []
    for row in rows:
        row.sort(key=lambda b: -b.box[2])
        text = " ".join(b.text for b in row if b.text.strip())
        weight = sum(max(len(b.text), 1) for b in row)
        conf = sum(b.confidence * max(len(b.text), 1) for b in row) / weight
        box = (
            min(b.box[0] for b in row),
            min(b.box[1] for b in row),
            max(b.box[2] for b in row),
            max(b.box[3] for b in row),
        )
        if text:
            out.append(OcrLine(text, conf, box))
    return out


ENGINE_NAMES = ("tesseract", "paddle")


def get_engine(name: str) -> Engine:
    if name == "tesseract":
        from app.ocr.tesseract import TesseractEngine

        return TesseractEngine()
    if name == "paddle":
        from app.ocr.paddle import PaddleEngine

        return PaddleEngine()
    raise ValueError(f"unknown OCR engine: {name}")
