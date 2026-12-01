"""Photo evidence: checks, hashing, metadata and the EXIF-free served copy.

- Only JPEG, PNG and WebP are accepted, recognised by their content (magic bytes), not
  the file name or the declared content type.
- Size limit 10 MB; images over 40 megapixels are refused (decompression-bomb guard).
- SHA-256 of the ORIGINAL bytes detects exact re-use of a photo; a 64-bit difference
  hash (dHash) detects near-identical photos (re-saved, slightly cropped).
- The original is kept unchanged (evidence). Users are served a re-encoded JPEG without
  EXIF. From the metadata only capture time and camera make/model are kept; GPS is
  never stored (GPS is outside the pilot scope).
"""

import hashlib
import io
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
SERVED_MAX_SIDE = 2000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS

_SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
)


class PhotoError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ProcessedPhoto:
    mime: str
    extension: str
    original: bytes
    served: bytes
    sha256: str
    dhash: str
    width: int
    height: int
    captured_at: datetime | None
    exif: dict[str, Any]


def sniff(data: bytes) -> tuple[str, str]:
    for magic, mime, ext in _SIGNATURES:
        if data.startswith(magic):
            return mime, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    raise PhotoError("unsupported_image_type")


def dhash(image: Image.Image) -> str:
    """64-bit difference hash: compares neighbouring pixels of a 9x8 greyscale thumbnail."""
    small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    px = small.tobytes()  # one byte per pixel in "L" mode
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return f"{bits:016x}"


_EXIF_KEEP = {271: "make", 272: "model", 305: "software", 36867: "datetime_original"}


def _metadata(image: Image.Image) -> tuple[dict[str, Any], datetime | None]:
    exif: dict[str, Any] = {}
    try:
        raw = image.getexif()
        merged = dict(raw)
        merged.update(raw.get_ifd(0x8769))  # Exif sub-IFD holds DateTimeOriginal
    except Exception:  # noqa: BLE001 - malformed EXIF must not block an upload
        return {}, None
    for tag, name in _EXIF_KEEP.items():
        value = merged.get(tag)
        if isinstance(value, bytes):
            value = value.decode(errors="replace")
        if value not in (None, ""):
            exif[name] = str(value).strip("\x00 ")[:100]
    captured = None
    if "datetime_original" in exif:
        try:  # EXIF time has no zone; it is the phone's local (Cairo) time
            captured = datetime.strptime(exif["datetime_original"], "%Y:%m:%d %H:%M:%S").replace(
                tzinfo=ZoneInfo("Africa/Cairo")
            )
        except ValueError:
            captured = None
    return exif, captured


def process(data: bytes) -> ProcessedPhoto:
    if not data:
        raise PhotoError("empty_file")
    if len(data) > MAX_BYTES:
        raise PhotoError("image_too_large")
    mime, ext = sniff(data)
    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()  # structural check (truncated / corrupt files)
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise PhotoError("corrupt_image") from None
    exif, captured = _metadata(image)
    upright = ImageOps.exif_transpose(image)  # phone photos are often stored rotated
    width, height = upright.size

    served_img = upright.convert("RGB")
    served_img.thumbnail((SERVED_MAX_SIDE, SERVED_MAX_SIDE))
    buf = io.BytesIO()
    served_img.save(buf, "JPEG", quality=85, optimize=True)  # no exif= -> metadata dropped

    return ProcessedPhoto(
        mime=mime,
        extension=ext,
        original=data,
        served=buf.getvalue(),
        sha256=hashlib.sha256(data).hexdigest(),
        dhash=dhash(upright),
        width=width,
        height=height,
        captured_at=captured,
        exif=exif,
    )


def storage_keys(transaction_id: uuid.UUID, attachment_id: uuid.UUID, ext: str) -> tuple[str, str]:
    base = f"{transaction_id}/{attachment_id}"
    return f"originals/{base}.{ext}", f"served/{base}.jpg"
