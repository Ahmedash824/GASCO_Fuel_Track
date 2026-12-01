"""User administration: list, view, create, edit, reset password, lock/unlock, devices."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require
from app.core.db import get_db
from app.core.permissions import Permission
from app.models import Device, User
from app.schemas.users import (
    DeviceOut,
    PasswordResetIn,
    ReasonIn,
    UserCreate,
    UserOut,
    UserPage,
    UserUpdate,
)
from app.services import users as user_service
from app.services.users import UserRuleError

router = APIRouter(tags=["users"])

RoleFilter = Literal["driver", "supervisor", "fleet_admin", "manager", "auditor", "sys_admin"]
StatusFilter = Literal["active", "locked", "inactive"]


def _http_error(exc: UserRuleError) -> HTTPException:
    return HTTPException(exc.status_code, detail=exc.code)


def _target(db: Session, actor: User, user_id: uuid.UUID) -> User:
    try:
        return user_service.get_visible_user(db, actor, user_id)
    except UserRuleError as exc:
        raise _http_error(exc) from None


@router.get("/users", response_model=UserPage)
def list_users(
    q: str | None = Query(default=None, max_length=100),
    role: RoleFilter | None = None,
    status_: StatusFilter | None = Query(default=None, alias="status"),
    department_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: User = Depends(require(Permission.USERS_READ)),
    db: Session = Depends(get_db),
) -> UserPage:
    where = [user_service.visible_users_clause(actor)]
    if q:
        like = f"%{q.strip()}%"
        where.append(
            or_(
                User.employee_no.ilike(like),
                User.full_name_ar.ilike(like),
                User.full_name_en.ilike(like),
                User.email.ilike(like),
            )
        )
    if role:
        where.append(User.role == role)
    if status_:
        where.append(User.status == status_)
    if department_id:
        where.append(User.department_id == department_id)

    total = db.scalar(select(func.count()).select_from(User).where(*where)) or 0
    rows = db.scalars(
        select(User).where(*where).order_by(User.employee_no).limit(limit).offset(offset)
    ).all()
    return UserPage(items=[UserOut.model_validate(u) for u in rows], total=total)


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    request: Request,
    actor: User = Depends(require(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    data = body.model_dump(exclude={"initial_password"})
    try:
        user = user_service.create_user(
            db,
            actor=actor,
            data=data,
            initial_password=body.initial_password,
            ip=client_ip(request),
        )
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()
    return UserOut.model_validate(user)


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID,
    actor: User = Depends(require(Permission.USERS_READ)),
    db: Session = Depends(get_db),
) -> UserOut:
    return UserOut.model_validate(_target(db, actor, user_id))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    request: Request,
    actor: User = Depends(require(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    target = _target(db, actor, user_id)
    try:
        user_service.update_user(
            db,
            actor=actor,
            target=target,
            changes=body.model_dump(exclude_unset=True),
            ip=client_ip(request),
        )
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()
    return UserOut.model_validate(target)


@router.post("/users/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: uuid.UUID,
    body: PasswordResetIn,
    request: Request,
    actor: User = Depends(require(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> None:
    target = _target(db, actor, user_id)
    try:
        user_service.reset_password(
            db, actor=actor, target=target, new_password=body.new_password, ip=client_ip(request)
        )
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()


@router.post("/users/{user_id}/lock", response_model=UserOut)
def lock_user(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    actor: User = Depends(require(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    target = _target(db, actor, user_id)
    try:
        user_service.lock_user(
            db, actor=actor, target=target, reason=body.reason, ip=client_ip(request)
        )
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()
    return UserOut.model_validate(target)


@router.post("/users/{user_id}/unlock", response_model=UserOut)
def unlock_user(
    user_id: uuid.UUID,
    request: Request,
    actor: User = Depends(require(Permission.USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    target = _target(db, actor, user_id)
    try:
        user_service.unlock_user(db, actor=actor, target=target, ip=client_ip(request))
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()
    return UserOut.model_validate(target)


@router.get("/users/{user_id}/devices", response_model=list[DeviceOut])
def list_devices(
    user_id: uuid.UUID,
    actor: User = Depends(require(Permission.USERS_READ)),
    db: Session = Depends(get_db),
) -> list[DeviceOut]:
    target = _target(db, actor, user_id)
    rows = db.scalars(
        select(Device).where(Device.user_id == target.id).order_by(Device.registered_at.desc())
    ).all()
    return [DeviceOut.model_validate(d) for d in rows]


@router.post("/devices/{device_id}/revoke", response_model=DeviceOut)
def revoke_device(
    device_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    actor: User = Depends(require(Permission.DEVICES_MANAGE)),
    db: Session = Depends(get_db),
) -> DeviceOut:
    try:
        device = user_service.revoke_device(
            db, actor=actor, device_id=device_id, reason=body.reason, ip=client_ip(request)
        )
    except UserRuleError as exc:
        db.rollback()
        raise _http_error(exc) from None
    db.commit()
    return DeviceOut.model_validate(device)
