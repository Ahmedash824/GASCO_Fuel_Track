"""authentication: lockout, token versioning, refresh-token families, device uniqueness

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Short names: target_metadata's naming convention adds the "ck_users_" prefix.
    op.create_check_constraint("token_version_non_negative", "users", "token_version >= 0")

    op.add_column("devices", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint("uq_devices_user_id", "devices", ["user_id", "device_fingerprint"])

    # Existing rows (none outside dev) each become their own family.
    op.add_column(
        "refresh_tokens",
        sa.Column(
            "family_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
    )
    op.alter_column("refresh_tokens", "family_id", server_default=None)
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_family_id", table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "family_id")
    op.drop_constraint("uq_devices_user_id", "devices", type_="unique")
    op.drop_column("devices", "last_seen_at")
    op.drop_constraint("token_version_non_negative", "users", type_="check")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "token_version")
    op.drop_column("users", "locked_until")
