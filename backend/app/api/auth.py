from __future__ import annotations

from fastapi import APIRouter, Response

from app.config import settings
from app.constants import SESSION_COOKIE_PATH, SESSION_COOKIE_SAMESITE
from app.deps import AuthServiceDep, CurrentUser
from app.schemas.auth import AuthRequest, UserOut

router = APIRouter(prefix="/auth", tags=["认证"])


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite=SESSION_COOKIE_SAMESITE,
        path=SESSION_COOKIE_PATH,
    )


@router.post("/register", response_model=UserOut)
async def register(
    payload: AuthRequest, response: Response, auth_service: AuthServiceDep
) -> UserOut:
    user, token = await auth_service.register(payload.username, payload.password)
    _set_session_cookie(response, token)
    return UserOut.model_validate(user)


@router.post("/login", response_model=UserOut)
async def login(
    payload: AuthRequest, response: Response, auth_service: AuthServiceDep
) -> UserOut:
    user, token = await auth_service.login(payload.username, payload.password)
    _set_session_cookie(response, token)
    return UserOut.model_validate(user)


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=settings.session_cookie, path=SESSION_COOKIE_PATH)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
