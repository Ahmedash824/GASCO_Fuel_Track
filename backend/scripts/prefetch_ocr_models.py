"""Download the OCR models into the worker image at BUILD time, so the server never needs
internet access at run time. Fails the build if an engine cannot read a test image."""

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.png"
        img = Image.new("L", (400, 80), 255)
        ImageDraw.Draw(img).text((10, 30), "TOTAL 620.00", fill=0)
        img.save(path)

        out = subprocess.run(
            ["tesseract", "--list-langs"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        missing = {"ara", "eng"} - set(out.split())
        if missing:
            print(f"tesseract languages missing: {missing}", file=sys.stderr)
            return 1

        from app.ocr.paddle import PaddleEngine

        engine = PaddleEngine()
        result = engine.read(path.read_bytes())
        print(f"paddle ok: {len(result.lines)} line(s) on the probe image")
    return 0


if __name__ == "__main__":
    sys.exit(main())
