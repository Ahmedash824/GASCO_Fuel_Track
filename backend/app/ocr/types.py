"""Engine-neutral OCR data types."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class OcrLine:
    """One line of text as read by an engine. `box` is (x0, y0, x1, y1) in pixels of the
    image the engine saw; `confidence` is 0..1."""

    text: str
    confidence: float
    box: tuple[int, int, int, int] = (0, 0, 0, 0)

    @property
    def height(self) -> int:
        return self.box[3] - self.box[1]


@dataclass
class OcrRead:
    engine: str
    engine_version: str
    lines: list[OcrLine]
    duration_ms: int = 0

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def lines_json(self) -> list[dict[str, Any]]:
        return [
            {"text": ln.text, "confidence": round(ln.confidence, 3), "box": list(ln.box)}
            for ln in self.lines
        ]


@dataclass(frozen=True)
class FieldValue:
    """A proposed value. `source`: "ocr" (read from the image) or "derived" (computed from
    two other fields, e.g. total / quantity = price)."""

    value: str
    confidence: float
    source: str = "ocr"
    line: int | None = None

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "value": self.value,
            "confidence": round(self.confidence, 3),
            "source": self.source,
        }
        if self.line is not None:
            out["line"] = self.line
        return out


@dataclass
class Extraction:
    fields: dict[str, FieldValue] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {name: fv.as_json() for name, fv in self.fields.items()}
