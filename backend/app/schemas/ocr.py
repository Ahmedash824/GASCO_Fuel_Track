"""OCR API shapes (Phase 7)."""

import uuid
from typing import Literal

from pydantic import BaseModel

OcrStatusLiteral = Literal["queued", "running", "done", "failed"]


class OcrField(BaseModel):
    value: str
    confidence: float
    source: Literal["ocr", "derived"]
    # True when the value should be checked by a person (below the confidence threshold,
    # or derived rather than read). The phone highlights these fields.
    check: bool


class OcrScanOut(BaseModel):
    id: uuid.UUID
    status: OcrStatusLiteral
    fields: dict[str, OcrField]
    error: str | None


class OcrInfo(BaseModel):
    """OCR state of a transaction's receipt, for the verification screen."""

    status: OcrStatusLiteral | None
    engine: str | None
    error: str | None
    check_below: float


def field_view(raw: dict[str, object] | None, threshold: float) -> dict[str, OcrField]:
    out: dict[str, OcrField] = {}
    for name, item in (raw or {}).items():
        if not isinstance(item, dict):
            continue
        confidence = float(item.get("confidence", 0))
        source = "derived" if item.get("source") == "derived" else "ocr"
        out[name] = OcrField(
            value=str(item.get("value", "")),
            confidence=confidence,
            source=source,
            check=source == "derived" or confidence < threshold,
        )
    return out
