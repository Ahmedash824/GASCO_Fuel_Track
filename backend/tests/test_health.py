import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import __version__
from app.core.db import get_db
from app.core.logging import JsonFormatter
from app.main import create_app


def test_health_ok(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": __version__, "database": "ok"}


def test_health_reports_database_down_as_503() -> None:
    class BrokenSession:
        def execute(self, *_args: object, **_kw: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app = create_app()
    app.dependency_overrides[get_db] = lambda: BrokenSession()
    with TestClient(app) as c:
        res = c.get("/api/v1/health")
    assert res.status_code == 503
    assert res.json()["database"] == "unavailable"
    assert res.json()["status"] == "degraded"


def test_request_id_generated_and_echoed(client: TestClient) -> None:
    generated = client.get("/api/v1/health").headers["X-Request-ID"]
    assert len(generated) == 32

    supplied = client.get("/api/v1/health", headers={"X-Request-ID": "abc-123"})
    assert supplied.headers["X-Request-ID"] == "abc-123"


def test_oversized_request_id_is_replaced(client: TestClient) -> None:
    res = client.get("/api/v1/health", headers={"X-Request-ID": "x" * 500})
    assert res.headers["X-Request-ID"] != "x" * 500


def test_openapi_docs_available(client: TestClient) -> None:
    assert client.get("/api/openapi.json").status_code == 200


@pytest.mark.parametrize("arabic", ["خطأ في عداد المسافة"])
def test_json_log_format_keeps_arabic_and_extras(arabic: str) -> None:
    record = logging.makeLogRecord({"name": "t", "levelname": "INFO", "msg": arabic})
    record.vehicle = "ABC-123"
    line = json.loads(JsonFormatter().format(record))
    assert line["msg"] == arabic
    assert line["vehicle"] == "ABC-123"
    assert line["level"] == "INFO"


def test_production_publishes_no_api_docs(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("FUELTRACK_ENVIRONMENT", "production")
    monkeypatch.setenv("FUELTRACK_JWT_SECRET", "p" * 48)
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        assert client.get("/api/docs").status_code == 404
        assert client.get("/api/openapi.json").status_code == 404
    finally:
        get_settings.cache_clear()
