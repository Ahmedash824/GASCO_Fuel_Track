"""Authentication endpoints.

Web clients: refresh token in an httpOnly, SameSite=Strict cookie scoped to /api/v1/auth;
the access token is kept in memory by the SPA.
Mobile clients (login with a `device`): refresh token returned in the JSON body and kept
in the phone's secure storage.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, authenticated, client_ip
from app.core.config import get_settings
from app.core.db import get_db
from app.schemas.auth import ChangePasswordIn, LoginIn, MeOut, RefreshIn, TokenOut
from app.services import auth as auth_service
from app.services.auth import AuthError, DeviceInfo, TokenPair

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "ft_refresh"
COOKIE_PATH = "/api/v1/auth"


def _http_error(exc: AuthError) -> HTTPException:
    detail: object = {"code": exc.code, "problems": exc.details} if exc.details else exc.code
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return HTTPException(exc.status_code, detail=detail, headers=headers)


def _respond(response: Response, pair: TokenPair, *, as_cookie: bool) -> TokenOut:
    if as_cookie:
        response.set_cookie(
            REFRESH_COOKIE,
            pair.refresh_token,
            max_age=get_settings().refresh_token_days_web * 86400,
            path=COOKIE_PATH,
            httponly=True,
            secure=get_settings().secure_cookies,
            samesite="strict",
        )
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=pair.access_token,
        expires_in=pair.expires_in,
        refresh_token=None if as_cookie else pair.refresh_token,
        user=MeOut.of(pair.user),
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        secure=get_settings().secure_cookies,
        samesite="strict",
    )


@router.post("/login", response_model=TokenOut)
def login(
    body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)
) -> TokenOut:
    device = (
        DeviceInfo(body.device.fingerprint, body.device.platform, body.device.app_version)
        if body.device
        else None
    )
    try:
        pair = auth_service.login(
            db,
            employee_no=body.employee_no,
            password=body.password,
            device=device,
            ip=client_ip(request),
        )
    except AuthError as exc:
        db.commit()  # keep failed-login counters, lockouts and audit rows
        raise _http_error(exc) from None
    db.commit()
    return _respond(response, pair, as_cookie=device is None)


@router.post("/refresh", response_model=TokenOut)
def refresh(
    request: Request,
    response: Response,
    body: RefreshIn | None = None,
    db: Session = Depends(get_db),
) -> TokenOut | JSONResponse:
    from_body = body.refresh_token if body else None
    token = from_body or request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid_refresh_token")
    try:
        pair = auth_service.refresh(db, refresh_token=token, ip=client_ip(request))
    except AuthError as exc:
        db.commit()  # keep reuse-detection revocations
        if from_body:
            raise _http_error(exc) from None
        # Web: also drop the dead cookie so the SPA goes straight to the login page.
        failed = JSONResponse({"detail": exc.code}, status_code=exc.status_code)
        _clear_cookie(failed)
        return failed
    db.commit()
    return _respond(response, pair, as_cookie=not from_body)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    body: RefreshIn | None = None,
    db: Session = Depends(get_db),
) -> Response:
    token = (body.refresh_token if body else None) or request.cookies.get(REFRESH_COOKIE)
    if token:
        auth_service.logout(db, refresh_token=token, ip=client_ip(request))
        db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    _clear_cookie(response)
    return response


@router.get("/me", response_model=MeOut)
def me(ctx: AuthContext = Depends(authenticated)) -> MeOut:
    # Uses `authenticated`, not `current_user`: a user with a pending forced password
    # change still needs to load their profile to show the change-password screen.
    return MeOut.of(ctx.user)


@router.post("/change-password", response_model=TokenOut)
def change_password(
    body: ChangePasswordIn,
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(authenticated),
    db: Session = Depends(get_db),
) -> TokenOut:
    try:
        pair = auth_service.change_password(
            db,
            user=ctx.user,
            current_password=body.current_password,
            new_password=body.new_password,
            device_id=ctx.device_id,
            ip=client_ip(request),
        )
    except AuthError as exc:
        db.commit()  # keep the audit row of a failed attempt
        raise _http_error(exc) from None
    db.commit()
    return _respond(response, pair, as_cookie=ctx.device_id is None)
