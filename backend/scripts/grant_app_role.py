"""Grant the API's least-privilege database role access to the tables (production).

Run after every migration, as the schema OWNER (the migrate service does this):

    alembic upgrade head && python -m scripts.grant_app_role

- Data access only: SELECT/INSERT/UPDATE/DELETE on tables, USAGE/SELECT on sequences.
- No DDL (the role owns nothing and cannot CREATE in the schema).
- audit_log: SELECT and INSERT only (also blocked for UPDATE/DELETE by a trigger).
- alembic_version: no access.
Does nothing if the role does not exist (development uses the owner directly).
"""

import os
import sys

from sqlalchemy import Connection, text

from app.core.db import get_engine

APPEND_ONLY = ("audit_log",)
NO_ACCESS = ("alembic_version",)


def apply_grants(conn: Connection, role: str) -> bool:
    exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
    if not exists:
        return False
    quoted = conn.execute(text("SELECT quote_ident(:r)"), {"r": role}).scalar_one()
    tables = conn.execute(
        text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
    ).scalars()
    for table in tables:
        ident = conn.execute(text("SELECT quote_ident(:t)"), {"t": table}).scalar_one()
        conn.execute(text(f"REVOKE ALL ON TABLE public.{ident} FROM {quoted}"))
        if table in NO_ACCESS:
            continue
        privileges = "SELECT, INSERT" if table in APPEND_ONLY else "SELECT, INSERT, UPDATE, DELETE"
        conn.execute(text(f"GRANT {privileges} ON TABLE public.{ident} TO {quoted}"))
    conn.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted}"))
    return True


def main() -> int:
    role = os.environ.get("FUELTRACK_APP_DB_ROLE", "fueltrack_app")
    with get_engine().begin() as conn:
        applied = apply_grants(conn, role)
    print(f"grants for {role}: {'applied' if applied else 'role not present, skipped'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
