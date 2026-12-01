"""OCR worker: `python -m app.worker`.

One job at a time per process (OCR is CPU-bound; run more containers to scale, the claim
query is safe for several workers). Each job is its own transaction: claim and commit, read,
then store the outcome and commit, so a crash mid-read leaves the job `running`, and it is
retried after STALE_RUNNING. SIGTERM finishes the current job, then exits.
"""

import io
import logging
import signal
import time
from types import FrameType

from PIL import Image

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.logging import configure_logging
from app.core.storage import get_storage
from app.ocr.engines import get_engine
from app.services import ocr

log = logging.getLogger("app.worker")

IDLE_SLEEP_S = 0.5
HOUSEKEEPING_EVERY_S = 60


class Worker:
    def __init__(self) -> None:
        settings = get_settings()
        self.engine = get_engine(settings.ocr_engine)
        self.storage = get_storage()
        self.sessions = get_sessionmaker()
        self.stopping = False
        self.last_housekeeping = 0.0

    def stop(self, _signum: int, _frame: FrameType | None) -> None:
        log.info("stopping after the current job")
        self.stopping = True

    def run_once(self) -> bool:
        """Process one job if there is one. Returns True if a job was processed."""
        with self.sessions() as db:
            row = ocr.claim(db)
            if row is None:
                db.commit()
                return False
            db.commit()
            started = time.perf_counter()
            ocr.process(db, row, self.engine, self.storage)
            db.commit()
            log.info(
                "ocr job done",
                extra={
                    "job": str(row.id),
                    "purpose": row.purpose,
                    "status": row.status,
                    "error": row.error,
                    "fields": sorted((row.fields or {}).keys()),
                    "ms": round((time.perf_counter() - started) * 1000),
                },
            )
            return True

    def housekeeping(self) -> None:
        if time.monotonic() - self.last_housekeeping < HOUSEKEEPING_EVERY_S:
            return
        self.last_housekeeping = time.monotonic()
        with self.sessions() as db:
            touched = ocr.expire_prefill(db, self.storage)
            db.commit()
        if touched:
            log.info("expired pre-fill jobs", extra={"count": touched})

    def warm_up(self) -> None:
        """Load the engine's models now, not on the first job: PaddleOCR takes ~10 s to
        load, and the first job is often a driver waiting for pre-fill."""
        blank = io.BytesIO()
        Image.new("L", (64, 32), 255).save(blank, "PNG")
        started = time.perf_counter()
        try:
            self.engine.read(blank.getvalue())
        except Exception:  # a broken engine shows up on real jobs too; keep starting
            log.exception("ocr engine warm-up failed")
            return
        log.info("ocr engine ready", extra={"ms": round((time.perf_counter() - started) * 1000)})

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        log.info("ocr worker started", extra={"engine": self.engine.name})
        self.warm_up()
        while not self.stopping:
            try:
                self.housekeeping()
                if not self.run_once():
                    time.sleep(IDLE_SLEEP_S)
            except Exception:  # database restart etc.: log, back off, carry on
                log.exception("worker loop error")
                time.sleep(5)


def main() -> None:
    configure_logging(get_settings().log_level)
    Worker().run()


if __name__ == "__main__":
    main()
