"""First system-administrator bootstrap (scripts/create_admin.py)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog
from scripts.create_admin import BootstrapError, create_first_admin
from tests import factories as f


def test_creates_admin_who_can_log_in(client: TestClient, db: Session) -> None:
    user = create_first_admin(
        db, employee_no=" adm-1 ", name_ar="مدير النظام", password="Bootstrap-Secret-1"
    )
    assert (user.employee_no, user.role, user.must_change_password) == ("ADM-1", "sys_admin", False)
    assert db.scalars(select(AuditLog).where(AuditLog.action == "user.bootstrap_admin")).one()
    r = client.post(
        "/api/v1/auth/login", json={"employee_no": "ADM-1", "password": "Bootstrap-Secret-1"}
    )
    assert r.status_code == 200
    assert "users:manage" in r.json()["user"]["permissions"]


def test_refuses_when_an_admin_exists(db: Session) -> None:
    f.user(db, "sys_admin")
    with pytest.raises(BootstrapError, match="already exists"):
        create_first_admin(db, employee_no="ADM-2", name_ar="مدير", password="Bootstrap-Secret-1")


def test_refuses_weak_password(db: Session) -> None:
    with pytest.raises(BootstrapError, match="too_short"):
        create_first_admin(db, employee_no="ADM-3", name_ar="مدير", password="short")


def test_refuses_taken_employee_no(db: Session) -> None:
    existing = f.user(db, "driver")
    with pytest.raises(BootstrapError, match="already in use"):
        create_first_admin(
            db, employee_no=existing.employee_no, name_ar="مدير", password="Bootstrap-Secret-1"
        )
