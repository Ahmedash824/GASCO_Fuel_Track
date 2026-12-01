"""PaddleOCR 3 (PP-OCRv5 mobile detection + Arabic recognition), CPU only.

Models are downloaded into the image at build time (scripts/prefetch_ocr_models.py); at run
time PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK keeps it offline. The model is loaded once per
worker process (several seconds) and reused.
"""

import time
from functools import cache
from typing import Any

import numpy as np

from app.ocr.engines import merge_into_lines, prepare
from app.ocr.types import OcrLine, OcrRead

DET_MODEL = "PP-OCRv5_mobile_det"
# Named explicitly: with lang="ar", PaddleOCR 3.7 picks the general PP-OCRv6_medium_rec,
# which has no Arabic letters (it read only digits and Latin on Arabic receipts).
REC_MODEL = "arabic_PP-OCRv5_mobile_rec"


@cache
def _pipeline() -> Any:
    from paddleocr import PaddleOCR

    return PaddleOCR(
        text_detection_model_name=DET_MODEL,
        text_recognition_model_name=REC_MODEL,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        device="cpu",
        # Paddle 3.3 + oneDNN fails on PP-OCRv5 ("ConvertPirAttribute2RuntimeAttribute not
        # support"); the plain CPU kernels work.
        enable_mkldnn=False,
    )


@cache
def _version() -> str:
    import paddleocr

    return str(paddleocr.__version__)


class PaddleEngine:
    name = "paddle"

    def read(self, image: bytes) -> OcrRead:
        started = time.perf_counter()
        img = prepare(image).convert("RGB")
        arr = np.asarray(img)[:, :, ::-1]  # PaddleOCR expects BGR
        results = _pipeline().predict(arr)
        boxes: list[OcrLine] = []
        for res in results:
            texts = res["rec_texts"]
            scores = res["rec_scores"]
            rects = res["rec_boxes"]
            for text, score, rect in zip(texts, scores, rects, strict=False):
                if not str(text).strip():
                    continue
                x0, y0, x1, y1 = (int(v) for v in rect)
                boxes.append(OcrLine(str(text), float(score), (x0, y0, x1, y1)))
        return OcrRead(
            engine=self.name,
            engine_version=_version(),
            lines=merge_into_lines(boxes),
            duration_ms=round((time.perf_counter() - started) * 1000),
        )
