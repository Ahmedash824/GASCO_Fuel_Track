"""fleet master data: unique station names and licence numbers, canonical plates

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Full names here: unlike CHECK constraints (whose convention uses %(constraint_name)s),
    # the "uq" convention is built from the column, so an explicit name is used verbatim.
    op.create_unique_constraint("uq_stations_name", "stations", ["name"])
    op.create_unique_constraint("uq_driver_profiles_license_no", "driver_profiles", ["license_no"])

    # Data: plates typed as "ABC-123" (Latin letters, dash, digits) become the canonical
    # "ABC 123" produced by app.core.plates.normalise_plate. Arabic plates entered before
    # Phase 3 do not exist outside development.
    op.execute(
        "UPDATE vehicles SET plate_no = regexp_replace(plate_no, '^([A-Z]+)-([0-9]+)$', '\\1 \\2') "
        "WHERE plate_no ~ '^[A-Z]+-[0-9]+$'"
    )


def downgrade() -> None:
    op.drop_constraint("uq_driver_profiles_license_no", "driver_profiles", type_="unique")
    op.drop_constraint("uq_stations_name", "stations", type_="unique")
    # The plate rewrite is not reversed (canonical plates remain valid).
