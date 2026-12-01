"""Import every model so Base.metadata is complete (used by Alembic)."""

from app.models.analytics import ConsumptionSegment, ValidationRule
from app.models.base import Base
from app.models.fleet import FuelPrice, Station, Vehicle, VehicleAssignment
from app.models.identity import Device, DriverProfile, RefreshToken, User
from app.models.ocr import OcrResult
from app.models.organisation import Department, OperationalArea
from app.models.transactions import Attachment, AuditLog, FuelTransaction

__all__ = [
    "Attachment",
    "AuditLog",
    "Base",
    "ConsumptionSegment",
    "Department",
    "Device",
    "DriverProfile",
    "FuelPrice",
    "FuelTransaction",
    "OcrResult",
    "OperationalArea",
    "RefreshToken",
    "Station",
    "User",
    "ValidationRule",
    "Vehicle",
    "VehicleAssignment",
]
