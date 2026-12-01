"""Tesseract 5 (Arabic + English) through its command-line interface (no extra Python
package). Word results (TSV) are grouped into lines; line confidence is the mean word
confidence."""

import io
import subprocess
import time
from functools import cache

from app.ocr.engines import prepare
from app.ocr.types import OcrLine, OcrRead

TIMEOUT_S = 60


@cache
def _version() -> str:
    out = subprocess.run(
        ["tesseract", "--version"],
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout
    return out.splitlines()[0].replace("tesseract", "").strip()


class TesseractEngine:
    name = "tesseract"

    def __init__(self, languages: str = "ara+eng", psm: int = 6) -> None:
        # psm 6: a single uniform block of text, which fits a receipt column.
        self.languages = languages
        self.psm = psm

    def read(self, image: bytes) -> OcrRead:
        started = time.perf_counter()
        buf = io.BytesIO()
        prepare(image).save(buf, format="PNG")
        proc = subprocess.run(
            [
                "tesseract",
                "stdin",
                "stdout",
                "-l",
                self.languages,
                "--psm",
                str(self.psm),
                "tsv",
            ],
            input=buf.getvalue(),
            capture_output=True,
            check=True,
            timeout=TIMEOUT_S,
        )
        lines = parse_tsv(proc.stdout.decode("utf-8", errors="replace"))
        return OcrRead(
            engine=self.name,
            engine_version=_version(),
            lines=lines,
            duration_ms=round((time.perf_counter() - started) * 1000),
        )


def parse_tsv(tsv: str) -> list[OcrLine]:
    """Tesseract TSV -> lines. Columns: level page block par line word left top width
    height conf text. Words with conf -1 are layout rows, not text."""
    groups: dict[tuple[str, str, str], list[tuple[str, float, tuple[int, int, int, int]]]] = {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or not cols[11].strip():
            continue
        try:
            conf = float(cols[10])
            left, top, width, height = (int(c) for c in cols[6:10])
        except ValueError:
            continue
        if conf < 0:
            continue
        key = (cols[2], cols[3], cols[4])
        groups.setdefault(key, []).append(
            (cols[11].strip(), conf / 100, (left, top, left + width, top + height))
        )
    out: list[OcrLine] = []
    for words in groups.values():
        text = " ".join(w for w, _, _ in words)
        conf = sum(c for _, c, _ in words) / len(words)
        box = (
            min(b[0] for _, _, b in words),
            min(b[1] for _, _, b in words),
            max(b[2] for _, _, b in words),
            max(b[3] for _, _, b in words),
        )
        out.append(OcrLine(text, conf, box))
    out.sort(key=lambda ln: ln.box[1])
    return out
