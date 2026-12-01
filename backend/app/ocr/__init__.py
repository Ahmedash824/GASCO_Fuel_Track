"""OCR-assisted extraction (Phase 7).

- `engines`: the provider interface; `tesseract` and `paddle` implement it. Engines only
  turn an image into text lines with confidences. They run in the worker, never in the API.
- `normalise`: Arabic-Indic digits, Arabic letter variants, decimal separators.
- `receipt`: turns text lines into fuel receipt fields with a confidence per field.

OCR is assistive only: values are proposals the driver confirms, and a supervisor sees OCR
next to what the driver entered. Nothing is decided automatically from OCR.
"""
