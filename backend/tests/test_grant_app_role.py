"""The API's least-privilege database role (production). Role creation is transactional in
PostgreSQL, so the test role disappears with the test's rollback."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from scripts.grant_app_role import apply_grants

ROLE = "ft_test_app_role"


def _can(db: Session, table: str, privilege: str) -> bool:
    return bool(
        db.execute(
            text("SELECT has_table_privilege(:r, :t, :p)"),
            {"r": ROLE, "t": f"public.{table}", "p": privilege},
        ).scalar_one()
    )


def test_missing_role_is_skipped(db: Session) -> None:
    assert apply_grants(db.connection(), "no_such_role_here") is False


def test_grants_are_least_privilege(db: Session) -> None:
    db.execute(text(f"CREATE ROLE {ROLE} NOLOGIN"))
    assert apply_grants(db.connection(), ROLE) is True

    for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        assert _can(db, "fuel_transactions", privilege)
    assert not _can(db, "fuel_transactions", "TRUNCATE")
    # The audit trail can only grow.
    assert _can(db, "audit_log", "SELECT") and _can(db, "audit_log", "INSERT")
    assert not _can(db, "audit_log", "UPDATE") and not _can(db, "audit_log", "DELETE")
    assert not _can(db, "alembic_version", "SELECT")
    # No table is left without a decision.
    tables = db.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    ).scalars()
    for table in tables:
        if table != "alembic_version":
            assert _can(db, table, "SELECT"), table


def test_grants_are_reapplied_idempotently(db: Session) -> None:
    db.execute(text(f"CREATE ROLE {ROLE} NOLOGIN"))
    db.execute(text(f"GRANT UPDATE ON public.audit_log TO {ROLE}"))  # drift
    apply_grants(db.connection(), ROLE)
    apply_grants(db.connection(), ROLE)
    assert not _can(db, "audit_log", "UPDATE")
