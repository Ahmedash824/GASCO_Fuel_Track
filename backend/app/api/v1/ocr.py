"""OCR pre-fill for the driver app (Phase 7).

    POST /ocr/scans          raw receipt photo (image/jpeg|png|webp) -> 202 {id, status}
    GET  /ocr/scans/{id}     poll until status is done or failed (the phone gives up after
                             a few seconds and the driver types the values)

The photo is read on the GASCO server by the OCR worker and deleted once read; the evidence
copy is the one uploaded with the transaction afterwards.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import require
from app.core.db import get_db
from app.core.permissions import Permission
from app.core.storage import Storage, get_storage
from app.models import OcrResult, User
from app.schemas.ocr import OcrScanOut, field_view
from app.services import ocr

router = APIRouter(tags=["ocr"])


def _out(db: Session, row: OcrResult) -> OcrScanOut:
    return OcrScanOut(
        id=row.id,
        status=row.status,
        fields=field_view(row.fields, ocr.check_threshold(db)),
        error=row.error,
    )


@router.post("/ocr/scans", response_model=OcrScanOut, status_code=status.HTTP_202_ACCEPTED)
async def create_scan(
    request: Request,
    actor: User = Depends(require(Permission.TX_SUBMIT)),
    db: Session = Depends(get_db),
    storage: Storage = Depends(get_storage),
) -> OcrScanOut:
    data = await request.body()
    try:
        row = ocr.create_prefill(db, actor=actor, data=data, storage=storage)
    except ocr.OcrError as exc:
        db.rollback()
        raise HTTPException(exc.status, exc.code) from None
    db.commit()
    return _out(db, row)


@router.get("/ocr/scans/{scan_id}", response_model=OcrScanOut)
def get_scan(
    scan_id: uuid.UUID,
    actor: User = Depends(require(Permission.TX_SUBMIT)),
    db: Session = Depends(get_db),
) -> OcrScanOut:
    try:
        row = ocr.get_prefill(db, actor=actor, result_id=scan_id)
    except ocr.OcrError as exc:
        raise HTTPException(exc.status, exc.code) from None
    return _out(db, row)
