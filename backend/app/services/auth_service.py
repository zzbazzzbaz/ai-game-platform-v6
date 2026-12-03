from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.user import User

_hasher = PasswordHasher()


class AuthError(ValueError):
    """认证或注册校验失败。"""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_session_token(user_id: uuid.UUID) -> str:
    exp = int(time.time()) + settings.session_ttl_seconds
    payload = f"{user_id}.{exp}".encode()
    sig = hmac.new(settings.session_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    raw = f"{user_id}.{exp}.{sig}".encode()
    return base64.urlsafe_b64encode(raw).decode("utf-8")


def verify_session_token(token: str) -> uuid.UUID | None:
    try:
        decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
        uid_str, exp_str, sig = decoded.split(".")
        if int(exp_str) < int(time.time()):
            return None
        expected = hmac.new(
            settings.session_secret.encode("utf-8"),
            f"{uid_str}.{exp_str}".encode(),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return uuid.UUID(uid_str)
    except Exception:
        return None


async def register_user(session: AsyncSession, username: str, password: str) -> User:
    clean = username.strip()
    existing = await session.scalar(select(User).where(User.username == clean))
    if existing is not None:
        raise AuthError("该用户名已被注册")
    user = User(username=clean, password_hash=hash_password(password))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def authenticate_user(session: AsyncSession, username: str, password: str) -> User:
    clean = username.strip()
    user = await session.scalar(select(User).where(User.username == clean))
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("用户名或密码错误")
    return user
