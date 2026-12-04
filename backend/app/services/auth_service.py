from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.exceptions import BadRequestError, UnauthorizedError
from app.models.user import User


class AuthService:
    """用户注册、登录认证与签名 Session Token 管理服务。"""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = session_factory
        self._hasher = PasswordHasher()

    def hash_password(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except VerifyMismatchError:
            return False

    @staticmethod
    def _sign(payload: str) -> str:
        return hmac.new(
            settings.session_secret.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    @staticmethod
    async def _find_by_username(db: AsyncSession, username: str) -> User | None:
        return await db.scalar(select(User).where(User.username == username.strip()))

    def create_session_token(self, user_id: uuid.UUID) -> str:
        exp = int(time.time()) + settings.session_ttl_seconds
        payload = f"{user_id}.{exp}"
        sig = self._sign(payload)
        raw = f"{payload}.{sig}".encode()
        return base64.urlsafe_b64encode(raw).decode("utf-8")

    def verify_session_token(self, token: str) -> uuid.UUID | None:
        try:
            decoded = base64.urlsafe_b64decode(token.encode("utf-8")).decode("utf-8")
            uid_str, exp_str, sig = decoded.split(".")
            if int(exp_str) < int(time.time()):
                return None
            expected = self._sign(f"{uid_str}.{exp_str}")
            if not hmac.compare_digest(sig, expected):
                return None
            return uuid.UUID(uid_str)
        except Exception:
            return None

    async def register(self, username: str, password: str) -> tuple[User, str]:
        clean = username.strip()
        async with self._sessions() as db:
            if await self._find_by_username(db, clean) is not None:
                raise BadRequestError("该用户名已被注册")
            user = User(username=clean, password_hash=self.hash_password(password))
            db.add(user)
            await db.commit()
            await db.refresh(user)
        return user, self.create_session_token(user.id)

    async def login(self, username: str, password: str) -> tuple[User, str]:
        async with self._sessions() as db:
            user = await self._find_by_username(db, username)
        if user is None or not self.verify_password(password, user.password_hash):
            raise UnauthorizedError("用户名或密码错误")
        return user, self.create_session_token(user.id)

    async def get_authenticated_user(self, token: str | None) -> User:
        if not token:
            raise UnauthorizedError("未登录或会话已过期")
        user_id = self.verify_session_token(token)
        if user_id is None:
            raise UnauthorizedError("未登录或会话已过期")
        async with self._sessions() as db:
            user = await db.get(User, user_id)
        if user is None:
            raise UnauthorizedError("用户不存在")
        return user
