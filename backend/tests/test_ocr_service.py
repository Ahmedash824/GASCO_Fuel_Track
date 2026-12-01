"""OCR queue, pre-fill API, worker processing and the OCR_MISMATCH rule, with a fake engine
(the real engines are tested in the worker image: tests/test_ocr_engines.py)."""

import contextlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.storage import LocalStorage
from app.models import AuditLog, FuelTransaction, OcrResult, ValidationRule
from app.ocr.types import OcrLine, OcrRead
from app.services import ocr
from app.services.validation import ocr_mismatches
from app.worker import Worker
from tests.test_transactions_api import upload
from tests.tx_helpers import Auth, World, codes, direct_tx, jpeg, make_world, submit, tx_body

SCANS = "/api/v1/ocr/scans"
RECEIPT_LINES = [
    "محطة تجربة",
    "رقم الإيصال 4512",
    "الكمية 40.00 لتر",
    "السعر 15.50",
    "الإجمالي 620.00",
]


class FakeEngine:
    name = "fake"

    def __init__(self, texts: list[str] | None = None, fail: int = 0) -> None:
        self.texts = texts if texts is not None else RECEIPT_LINES
        self.fail = fail
        self.calls = 0

    def read(self, image: bytes) -> OcrRead:
        self.calls += 1
        assert image[:2] == b"\xff\xd8"  # a JPEG reaches the engine
        if self.calls <= self.fail:
            raise RuntimeError("engine crashed")
        lines = [OcrLine(t, 0.92, (0, i * 30, 300, i * 30 + 20)) for i, t in enumerate(self.texts)]
        return OcrRead("fake", "1.0", lines, duration_ms=5)


@pytest.fixture
def w(db: Session) -> World:
    return make_world(db)


@pytest.fixture
def ocr_on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("FUELTRACK_OCR_ENABLED", "true")


@pytest.fixture
def ocr_off(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Explicit: a developer's .env may switch OCR on for the dev stack.
    monkeypatch.setenv("FUELTRACK_OCR_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def run_all(db: Session, storage: LocalStorage, engine: FakeEngine | None = None) -> int:
    engine = engine or FakeEngine()
    done = 0
    while (row := ocr.claim(db)) is not None:
        ocr.process(db, row, engine, storage)
        done += 1
    db.flush()
    return done


def scan(client: TestClient, auth: Auth, user: Any, data: bytes | None = None) -> Any:
    return client.post(
        SCANS,
        content=data if data is not None else jpeg(scene=3),
        headers={**auth(user), "Content-Type": "image/jpeg"},
    )


# ----------------------------------------------------------------------------- pre-fill


@pytest.mark.usefixtures("ocr_off")
def test_prefill_unavailable_when_ocr_is_off(client: TestClient, auth: Auth, w: World) -> None:
    r = scan(client, auth, w.driver_user)
    assert r.status_code == 503 and r.json()["detail"] == "ocr_unavailable"


@pytest.mark.usefixtures("ocr_on")
def test_prefill_round_trip(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    r = scan(client, auth, w.driver_user)
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "queued" and r.json()["fields"] == {}
    row = db.get(OcrResult, uuid.UUID(r.json()["id"]))
    assert row is not None and row.image_key and storage.exists(row.image_key)

    assert run_all(db, storage) == 1
    got = client.get(f"{SCANS}/{row.id}", headers=auth(w.driver_user)).json()
    assert got["status"] == "done"
    fields = got["fields"]
    assert fields["quantity"]["value"] == "40.00"
    assert fields["unit_price"]["value"] == "15.50"
    assert fields["total_amount"]["value"] == "620.00"
    assert fields["receipt_no"]["value"] == "4512"
    assert fields["total_amount"]["check"] is False  # consistent triple: confident
    assert fields["station_name"]["check"] is True  # header guess: low confidence
    # The temporary image is gone once read.
    db.refresh(row)
    assert row.image_key is None and row.engine == "fake"


@pytest.mark.usefixtures("ocr_on")
def test_prefill_is_private_to_the_sender(
    client: TestClient, auth: Auth, w: World, db: Session
) -> None:
    scan_id = scan(client, auth, w.driver_user).json()["id"]
    assert client.get(f"{SCANS}/{scan_id}", headers=auth(w.supervisor)).status_code == 404
    assert client.get(f"{SCANS}/{uuid.uuid4()}", headers=auth(w.driver_user)).status_code == 404
    # Read-only roles cannot use it at all.
    assert client.get(f"{SCANS}/{scan_id}", headers=auth(w.manager)).status_code == 403


@pytest.mark.usefixtures("ocr_on")
def test_prefill_rejects_non_images_and_floods(
    client: TestClient, auth: Auth, w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert scan(client, auth, w.driver_user, b"<svg/>").status_code == 422
    monkeypatch.setenv("FUELTRACK_OCR_PREFILL_PER_10MIN", "2")
    get_settings.cache_clear()
    assert scan(client, auth, w.driver_user).status_code == 202
    assert scan(client, auth, w.driver_user).status_code == 202
    r = scan(client, auth, w.driver_user)
    assert r.status_code == 429 and r.json()["detail"] == "too_many_requests"


@pytest.mark.usefixtures("ocr_on")
def test_stale_prefill_expires_and_image_is_deleted(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    row = db.get(OcrResult, uuid.UUID(scan(client, auth, w.driver_user).json()["id"]))
    assert row is not None
    key = row.image_key
    assert key is not None
    row.created_at = datetime.now(UTC) - timedelta(minutes=10)
    db.flush()
    assert ocr.expire_prefill(db, storage) == 1
    assert row.status == "failed" and row.error == "expired"
    assert row.image_key is None and not storage.exists(key)
    assert run_all(db, storage) == 0  # nothing left to do


@pytest.mark.usefixtures("ocr_on")
def test_expired_job_claimed_late_is_not_read(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    row = db.get(OcrResult, uuid.UUID(scan(client, auth, w.driver_user).json()["id"]))
    assert row is not None
    row.created_at = datetime.now(UTC) - timedelta(minutes=10)
    db.flush()
    engine = FakeEngine()
    run_all(db, storage, engine)
    assert engine.calls == 0 and row.status == "failed" and row.error == "expired"


# ----------------------------------------------------------------------------- worker


@pytest.mark.usefixtures("ocr_on")
def test_engine_failure_is_retried_then_failed(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    row = db.get(OcrResult, uuid.UUID(scan(client, auth, w.driver_user).json()["id"]))
    assert row is not None
    flaky = FakeEngine(fail=1)
    run_all(db, storage, flaky)
    assert row.status == "done" and row.attempts == 2  # failed once, then read

    row2 = db.get(OcrResult, uuid.UUID(scan(client, auth, w.driver_user).json()["id"]))
    assert row2 is not None
    broken = FakeEngine(fail=99)
    run_all(db, storage, broken)
    assert row2.status == "failed" and row2.error == "engine_error:RuntimeError"
    assert row2.attempts == ocr.MAX_ATTEMPTS and row2.image_key is None


@pytest.mark.usefixtures("ocr_on")
def test_claim_order_and_stale_running_jobs(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=4))
    prefill_id = uuid.UUID(scan(client, auth, w.driver_user).json()["id"])
    first = ocr.claim(db)
    assert first is not None and first.id == prefill_id  # the waiting driver goes first
    # A worker that died mid-job: the job is taken again after STALE_RUNNING.
    first.started_at = datetime.now(UTC) - timedelta(minutes=10)
    db.flush()
    second = ocr.claim(db)
    assert second is not None and second.id == prefill_id and second.attempts == 2


@pytest.mark.usefixtures("ocr_on")
def test_worker_run_once(
    client: TestClient,
    auth: Auth,
    w: World,
    db: Session,
    storage: LocalStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("app.worker.get_engine", lambda _name: FakeEngine())
    monkeypatch.setattr("app.worker.get_storage", lambda: storage)
    worker = Worker()
    worker.sessions = lambda: contextlib.nullcontext(db)  # type: ignore[assignment,return-value]
    scan_id = scan(client, auth, w.driver_user).json()["id"]
    assert worker.run_once() is True
    assert worker.run_once() is False
    assert client.get(f"{SCANS}/{scan_id}", headers=auth(w.driver_user)).json()["status"] == "done"
    worker.housekeeping()  # runs without error on an empty queue


def test_worker_warms_up_the_engine_and_survives_a_broken_one(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class PngEngine(FakeEngine):
        def read(self, image: bytes) -> OcrRead:
            self.calls += 1
            assert image[:4] == b"\x89PNG"
            if self.fail:
                raise RuntimeError("model files missing")
            return OcrRead("fake", "1.0", [], duration_ms=1)

    engine = PngEngine()
    monkeypatch.setattr("app.worker.get_engine", lambda _name: engine)
    Worker().warm_up()
    assert engine.calls == 1

    engine = PngEngine(fail=1)
    Worker().warm_up()  # logged, not raised: the worker still starts
    assert "warm-up failed" in caplog.text


# ----------------------------------------------------------------------------- attachments


@pytest.mark.usefixtures("ocr_off")
def test_no_ocr_queued_when_off(client: TestClient, auth: Auth, w: World, db: Session) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=4))
    assert db.scalars(select(OcrResult)).first() is None


@pytest.mark.usefixtures("ocr_on")
def test_receipt_ocr_sets_values_and_flags_mismatch(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    # The driver typed 45 litres; the receipt says 40.
    tx = submit(
        client, auth, w.driver_user, tx_body(w, quantity="45.00", total_amount="697.50")
    ).json()
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=4))
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=6), kind="odometer")
    detail = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert detail["ocr"]["status"] == "queued" and detail["ocr_values"] is None

    assert run_all(db, storage) == 1  # the receipt only, not the odometer photo
    detail = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert detail["ocr"]["status"] == "done" and detail["ocr"]["check_below"] == 0.85
    assert detail["ocr_values"]["quantity"]["value"] == "40.00"
    assert "OCR_MISMATCH" in codes(detail)
    flag = next(f for f in detail["validation_flags"] if f["code"] == "OCR_MISMATCH")
    assert flag["severity"] == "info"
    # The test fill also has a random receipt number; the receipt says 4512.
    assert {d["field"] for d in flag["details"]["fields"]} == {
        "quantity",
        "total_amount",
        "receipt_no",
    }
    # Seeded as "info": shown, but the fill does not go to review because of it.
    assert detail["status"] == "submitted"
    assert db.scalars(
        select(AuditLog).where(AuditLog.action == "transaction.ocr", AuditLog.entity_id == tx["id"])
    ).first()


@pytest.mark.usefixtures("ocr_on")
def test_mismatch_as_warning_sends_to_review(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    rule = db.get(ValidationRule, "OCR_MISMATCH")
    assert rule is not None
    rule.severity = "warning"
    db.flush()
    tx = submit(
        client, auth, w.driver_user, tx_body(w, quantity="45.00", total_amount="697.50")
    ).json()
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=4))
    run_all(db, storage)
    detail = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert detail["status"] == "needs_review"


@pytest.mark.usefixtures("ocr_on")
def test_matching_receipt_raises_no_flag_and_values_are_immutable(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    tx = submit(client, auth, w.driver_user, tx_body(w, receipt_no="004512")).json()
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=4))
    run_all(db, storage)
    detail = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert "OCR_MISMATCH" not in codes(detail)  # leading zeros do not matter
    first = detail["ocr_values"]
    # A second receipt photo is read too, but the first reading stays the record.
    upload(client, auth, w.driver_user, tx["id"], jpeg(scene=7))
    run_all(db, storage, FakeEngine(["Total 999.00"]))
    again = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert again["ocr_values"] == first


@pytest.mark.usefixtures("ocr_on")
def test_prefill_result_reused_for_the_same_photo(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    photo = jpeg(scene=8)
    scan(client, auth, w.driver_user, photo)
    engine = FakeEngine()
    run_all(db, storage, engine)
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, tx["id"], photo)
    assert run_all(db, storage, engine) == 0 and engine.calls == 1  # read once only
    detail = client.get(f"/api/v1/transactions/{tx['id']}", headers=auth(w.supervisor)).json()
    assert detail["ocr"]["status"] == "done"
    assert detail["ocr_values"]["total_amount"]["value"] == "620.00"


@pytest.mark.usefixtures("ocr_on")
def test_other_drivers_prefill_is_not_reused(
    client: TestClient, auth: Auth, w: World, db: Session, storage: LocalStorage
) -> None:
    photo = jpeg(scene=8)
    scan(client, auth, w.supervisor, photo)  # someone else read the same picture
    run_all(db, storage)
    tx = submit(client, auth, w.driver_user, tx_body(w)).json()
    upload(client, auth, w.driver_user, tx["id"], photo)
    assert run_all(db, storage) == 1


# ----------------------------------------------------------------------------- rule logic


def _values(**fields: tuple[str, float, str]) -> dict[str, Any]:
    return {k: {"value": v, "confidence": c, "source": s} for k, (v, c, s) in fields.items()}


def test_mismatch_comparison_rules(db: Session, w: World) -> None:
    tx: FuelTransaction = direct_tx(
        db,
        w,
        quantity=Decimal("40.00"),
        unit_price=Decimal("15.500"),
        total_amount=Decimal("620.00"),
        receipt_no="A-0045",
        fueled_at=datetime(2026, 11, 30, 23, 30, tzinfo=UTC),  # 1 Dec in Cairo
    )
    common = {"min_confidence": 0.85, "tolerance_pct": Decimal(2)}
    all_fields = ["quantity", "unit_price", "total_amount", "receipt_no", "fueled_date"]

    def check(values: dict[str, Any]) -> set[str]:
        found = ocr_mismatches(tx, values, fields=all_fields, **common)  # type: ignore[arg-type]
        return {m["field"] for m in found}

    assert check(_values(quantity=("40.5", 0.9, "ocr"))) == set()  # within 2 %
    assert check(_values(quantity=("44.0", 0.9, "ocr"))) == {"quantity"}
    assert check(_values(quantity=("44.0", 0.6, "ocr"))) == set()  # not confident
    assert check(_values(quantity=("44.0", 0.9, "derived"))) == set()  # not read
    assert check(_values(receipt_no=("A45", 0.9, "ocr"))) == set()  # separators, zeros
    assert check(_values(receipt_no=("A46", 0.9, "ocr"))) == {"receipt_no"}
    assert check(_values(receipt_no=("A-0405", 0.9, "ocr"))) == {"receipt_no"}  # inner 0
    assert check(_values(fueled_date=("2026-12-01", 0.9, "ocr"))) == set()  # Cairo day
    assert check(_values(fueled_date=("2026-11-30", 0.9, "ocr"))) == {"fueled_date"}
    assert check(_values(unit_price=("n/a", 0.9, "ocr"))) == set()  # unreadable value
    assert check({"quantity": "not a dict"}) == set()
    tx.receipt_no = None
    assert check(_values(receipt_no=("A46", 0.9, "ocr"))) == set()  # empty: other rule
