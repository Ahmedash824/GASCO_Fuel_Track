"""CSV import of the pilot fleet (vehicles, drivers, assignments).

The CSV file is sent as the raw request body (Content-Type: text/csv), so no multipart
parser is needed. Always run with dry_run=true first; the web wizard does this.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import User
from app.schemas.fleet import ImportResult
from app.services import imports

router = APIRouter(prefix="/imports", tags=["imports"])

Kind = Literal["vehicles", "drivers", "assignments"]


@router.get("/{kind}/template", response_class=Response)
def template(kind: Kind, _: User = Depends(require(Permission.FLEET_MANAGE))) -> Response:
    return Response(
        content=imports.template_csv(kind).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="fueltrack-{kind}-template.csv"'},
    )


@router.post("/{kind}", response_model=ImportResult)
async def run_import(
    kind: Kind,
    request: Request,
    dry_run: bool = Query(default=True),
    actor: User = Depends(require(Permission.FLEET_MANAGE)),
    db: Session = Depends(get_db),
) -> ImportResult:
    body = await request.body()
    try:
        result = imports.run_import(
            db, kind=kind, data=body, actor=actor, dry_run=dry_run, ip=client_ip(request)
        )
    except imports.ImportFileError as exc:
        db.rollback()
        detail: object = {"code": exc.code, "problems": [exc.detail]} if exc.detail else exc.code
        raise HTTPException(422, detail=detail) from None
    db.commit()
    return result
