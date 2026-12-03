from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response, status

from app.config import settings
from app.deps import CurrentUser, DbSession
from app.schemas.auth import AuthRequest, UserOut
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["认证"])


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        path="/",
    )


@router.post("/register", response_model=UserOut)
async def register(payload: AuthRequest, response: Response, db: DbSession) -> UserOut:
    try:
        user = await auth_service.register_user(db, payload.username, payload.password)
    except AuthError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    _set_session_cookie(response, auth_service.create_session_token(user.id))
    return UserOut.model_validate(user)


@router.post("/login", response_model=UserOut)
async def login(payload: AuthRequest, response: Response, db: DbSession) -> UserOut:
    try:
        user = await auth_service.authenticate_user(db, payload.username, payload.password)
    except AuthError as err:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(err)) from err
    _set_session_cookie(response, auth_service.create_session_token(user.id))
    return UserOut.model_validate(user)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=settings.session_cookie, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
