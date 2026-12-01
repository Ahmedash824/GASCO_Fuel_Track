"""Read-only organisation lists (departments, areas) for form drop-downs.

Full CRUD for these is Phase 3 (Fleet Master Data).
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import Department, OperationalArea, User
from app.models.base import RecordStatus
from app.schemas.users import OrgUnitOut

router = APIRouter(tags=["organisation"])


@router.get("/departments", response_model=list[OrgUnitOut])
def list_departments(
    _: User = Depends(require(Permission.ORG_READ)), db: Session = Depends(get_db)
) -> list[OrgUnitOut]:
    rows = db.scalars(
        select(Department).where(Department.status == RecordStatus.ACTIVE).order_by(Department.code)
    ).all()
    return [OrgUnitOut.model_validate(r) for r in rows]


@router.get("/areas", response_model=list[OrgUnitOut])
def list_areas(
    _: User = Depends(require(Permission.ORG_READ)), db: Session = Depends(get_db)
) -> list[OrgUnitOut]:
    rows = db.scalars(
        select(OperationalArea)
        .where(OperationalArea.status == RecordStatus.ACTIVE)
        .order_by(OperationalArea.code)
    ).all()
    return [OrgUnitOut.model_validate(r) for r in rows]
