import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordStatus, Timestamps, UUIDPk, enum_check


class Department(UUIDPk, Timestamps, Base):
    __tablename__ = "departments"
    __table_args__ = (enum_check("status", RecordStatus),)

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_ar: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT")
    )
    cost_center: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default=RecordStatus.ACTIVE.value)
    external_ref: Mapped[str | None] = mapped_column(String(100))


class OperationalArea(UUIDPk, Timestamps, Base):
    __tablename__ = "operational_areas"
    __table_args__ = (enum_check("status", RecordStatus),)

    code: Mapped[str] = mapped_column(String(32), unique=True)
    name_ar: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), server_default=RecordStatus.ACTIVE.value)
