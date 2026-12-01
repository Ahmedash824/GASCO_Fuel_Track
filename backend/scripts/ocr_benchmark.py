"""OCR benchmark: run engines + the receipt parser over a labelled image set and report
per-field accuracy and speed.

    python -m scripts.ocr_benchmark DIR [--engines tesseract,paddle] [--out report.md]

DIR holds images and labels.csv with a `file` column plus any of: quantity, unit_price,
total_amount, receipt_no, fueled_date (and optionally `quality`). An empty label cell means
"not on this receipt / not labelled" and is not scored.

Per engine and field:
- exact: the proposed value equals the label (numbers compared as numbers; receipt numbers
  ignoring separators/zero padding);
- found: a value was proposed at all;
- confident-wrong: proposed WITHOUT a "check" mark but wrong. This is the costly error (a
  driver may accept it), so the confidence threshold is tuned to keep it near zero.

Runs locally on the GASCO server: images never leave it. Real receipts are never committed.
"""

import argparse
import csv
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.ocr.engines import ENGINE_NAMES, get_engine
from app.ocr.receipt import extract_receipt
from app.services.validation import RULE_DEFAULTS, _receipt_key

GROUPS = ("quality", "digits")  # optional labels.csv columns, reported separately
FIELDS = ("quantity", "unit_price", "total_amount", "receipt_no", "fueled_date")
THRESHOLD = float(RULE_DEFAULTS["OCR_MISMATCH"][1]["min_confidence"])


def same(name: str, proposed: str, label: str) -> bool:
    if name == "receipt_no":
        return _receipt_key(proposed) == _receipt_key(label)
    if name == "fueled_date":
        return proposed == label
    try:
        return Decimal(proposed) == Decimal(label)
    except InvalidOperation:
        return False


@dataclass
class Score:
    labelled: int = 0
    found: int = 0
    exact: int = 0
    confident: int = 0
    confident_wrong: int = 0


@dataclass
class EngineResult:
    scores: dict[str, Score] = field(default_factory=lambda: defaultdict(Score))
    # (grouping column, its value) -> field -> score; grouping columns: quality, digits
    by_group: dict[tuple[str, str], dict[str, Score]] = field(
        default_factory=lambda: defaultdict(lambda: defaultdict(Score))
    )
    times_ms: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    misses: list[str] = field(default_factory=list)


def run(directory: Path, engines: list[str], threshold: float) -> dict[str, EngineResult]:
    with (directory / "labels.csv").open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    results: dict[str, EngineResult] = {}
    for name in engines:
        engine = get_engine(name)
        engine.read((directory / rows[0]["file"]).read_bytes())  # warm-up: model loading
        res = EngineResult()
        for row in rows:
            image = (directory / row["file"]).read_bytes()
            try:
                read = engine.read(image)
            except Exception as exc:  # report and carry on: one bad image is a finding
                res.errors.append(f"{row['file']}: {type(exc).__name__}: {exc}")
                continue
            res.times_ms.append(read.duration_ms)
            proposed = extract_receipt(read.lines).fields
            groups = [(g, row[g]) for g in GROUPS if row.get(g)]
            for fname in FIELDS:
                label = (row.get(fname) or "").strip()
                if not label:
                    continue
                scores = [res.scores[fname]] + [res.by_group[g][fname] for g in groups]
                for score in scores:
                    score.labelled += 1
                fv = proposed.get(fname)
                if fv is None:
                    res.misses.append(f"{row['file']} {fname}: not found")
                    continue
                ok = same(fname, fv.value, label)
                confident = fv.source == "ocr" and fv.confidence >= threshold
                for score in scores:
                    score.found += 1
                    score.exact += ok
                    score.confident += confident
                    score.confident_wrong += confident and not ok
                if not ok:
                    res.misses.append(
                        f"{row['file']} {fname}: read {fv.value!r} "
                        f"({fv.confidence:.2f}, {fv.source}), label {label!r}"
                    )
        results[name] = res
    return results


def pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f} %" if whole else "-"


def report(results: dict[str, EngineResult], directory: Path, threshold: float) -> str:
    out = [
        f"# OCR benchmark: `{directory.name}`",
        "",
        f'Confidence threshold for "no check needed": {threshold}',
        "",
        "| Engine | Field | Labelled | Found | Exact | Confident | Confident-wrong |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, res in results.items():
        for fname in FIELDS:
            s = res.scores[fname]
            if not s.labelled:
                continue
            out.append(
                f"| {name} | {fname} | {s.labelled} | {pct(s.found, s.labelled)} | "
                f"**{pct(s.exact, s.labelled)}** | {pct(s.confident, s.labelled)} | "
                f"{s.confident_wrong} |"
            )
    for group in GROUPS:
        keys = sorted({k for res in results.values() for k in res.by_group if k[0] == group})
        if not keys:
            continue
        out += ["", f"## Exact match by {group}", ""]
        out.append("| Engine | Field | " + " | ".join(v for _, v in keys) + " |")
        out.append("|---|---|" + "---|" * len(keys))
        for name, res in results.items():
            for fname in FIELDS:
                cells = []
                for k in keys:
                    s = res.by_group[k][fname]
                    cells.append(f"{pct(s.exact, s.labelled)} ({s.labelled})")
                out.append(f"| {name} | {fname} | " + " | ".join(cells) + " |")
    out += ["", "## Speed (per image, after model loading)", ""]
    out.append("| Engine | Images | Median ms | p95 ms | Errors |")
    out.append("|---|---|---|---|---|")
    for name, res in results.items():
        t = sorted(res.times_ms)
        p95 = t[max(0, int(len(t) * 0.95) - 1)] if t else 0
        median = statistics.median(t) if t else 0
        out.append(f"| {name} | {len(t)} | {median:.0f} | {p95} | {len(res.errors)} |")
    for name, res in results.items():
        if res.misses or res.errors:
            out += ["", f"### {name}: misses", ""]
            out += [f"- {m}" for m in res.errors + res.misses]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--engines", default=",".join(ENGINE_NAMES))
    parser.add_argument("--threshold", type=float, default=THRESHOLD)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    engines = [e.strip() for e in args.engines.split(",") if e.strip()]
    text = report(run(args.directory, engines, args.threshold), args.directory, args.threshold)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
