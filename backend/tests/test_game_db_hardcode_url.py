from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app import constants
from app.agent.context import AgentDeps
from app.agent.tools.get_database_url import get_database_url
from app.config import settings
from app.exceptions import NotFoundError
from app.infra.cloudbase import CloudBaseClient
from app.infra.game_pg import GamePgClient
from app.infra.pg_lock import PgAdvisoryLocker, game_advisory_lock_key, game_db_advisory_lock_key
from app.models.game import Game
from app.models.user import User
from app.services.game_db_service import GameDbService
from app.services.sandbox_manager import SandboxManager
from app.utils.ids import game_sid


@asynccontextmanager
async def _isolated_db() -> AsyncIterator[
    tuple[AsyncEngine, async_sessionmaker[AsyncSession], list[uuid.UUID]]
]:
    engine = create_async_engine(settings.database_url, poolclass=pool.NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    created_user_ids: list[uuid.UUID] = []
    try:
        yield engine, session_factory, created_user_ids
    finally:
        if created_user_ids:
            async with session_factory() as db:
                for uid in created_user_ids:
                    user = await db.get(User, uid)
                    if user is not None:
                        await db.delete(user)
                await db.commit()
        await engine.dispose()


async def _create_test_game(
    session_factory: async_sessionmaker[AsyncSession],
    created_user_ids: list[uuid.UUID],
) -> Game:
    user = User(username=f"gamedb_test_{uuid.uuid4().hex[:12]}", password_hash="x")
    async with session_factory() as db:
        db.add(user)
        await db.flush()
        created_user_ids.append(user.id)
        game = Game(user_id=user.id, name="Game DB Test")
        db.add(game)
        await db.commit()
        await db.refresh(game)
        return game


def test_game_pg_client_random_password_and_url_format() -> None:
    client = GamePgClient()
    gid = uuid.uuid4()

    pw1 = client._generate_password()
    pw2 = client._generate_password()
    assert pw1 != pw2
    assert len(pw1) >= 24
    assert re.fullmatch(r"[A-Za-z0-9_-]+", pw1)

    url = client.build_url(gid, pw1)
    sid = game_sid(gid)
    assert url == (
        f"postgresql://game_{sid}_rw:{pw1}"
        f"@{settings.game_db_host}:{settings.game_db_port}/game_{sid}"
        f"?sslmode={settings.game_db_sslmode}"
    )
    assert game_db_advisory_lock_key(gid) != game_advisory_lock_key(gid)


def test_game_db_service_concurrent_provision_idempotent_with_pg_lock() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (engine, session_factory, created_user_ids):
            game = await _create_test_game(session_factory, created_user_ids)
            locker = PgAdvisoryLocker(engine)

            provision_calls = 0

            async def fake_provision(gid: uuid.UUID) -> str:
                nonlocal provision_calls
                provision_calls += 1
                await asyncio.sleep(0.05)
                client = GamePgClient()
                return client.build_url(gid, client._generate_password())

            game_pg = MagicMock(spec=GamePgClient)
            game_pg.provision_database = AsyncMock(side_effect=fake_provision)
            svc = GameDbService(game_pg, session_factory, locker)

            # 并发触发两次开通，PG 咨询锁串行化保护，底层仅开通一次并返回一致 URL
            url1, url2 = await asyncio.gather(
                svc.ensure_database_url(game.id),
                svc.ensure_database_url(game.id),
            )
            assert provision_calls == 1
            assert url1 == url2
            assert url1.startswith("postgresql://")

            # 后续再次获取直接走数据库缓存，不重复开通
            url3 = await svc.ensure_database_url(game.id)
            assert url3 == url1
            assert provision_calls == 1

            async with session_factory() as db:
                refreshed = await db.get(Game, game.id)
                assert refreshed is not None
                assert refreshed.db_url == url1

            with pytest.raises(NotFoundError, match="游戏项目不存在"):
                await svc.ensure_database_url(uuid.uuid4())

    asyncio.run(scenario())


def test_get_database_url_tool_returns_raw_url() -> None:
    gid = uuid.uuid4()
    expected = "postgresql://game_demo_rw:secret@db.example:5432/game_demo?sslmode=disable"
    game_db_svc = MagicMock()
    game_db_svc.ensure_database_url = AsyncMock(return_value=expected)

    deps = AgentDeps(
        user_id=uuid.uuid4(),
        game_id=gid,
        conversation_id=uuid.uuid4(),
        sandbox_manager=MagicMock(),
        game_db_service=game_db_svc,
        deploy_service=MagicMock(),
    )
    ctx = MagicMock()
    ctx.deps = deps

    result = asyncio.run(get_database_url(ctx))
    assert result == expected
    assert ".env" not in result
    assert "process.env" not in result
    game_db_svc.ensure_database_url.assert_awaited_once_with(gid)


def test_no_env_injection_in_sandbox_manager_or_cloudbase() -> None:
    assert not hasattr(SandboxManager, "inject_env")
    assert not hasattr(constants, "ENV_KEY_DATABASE_URL")

    captured: dict[str, object] = {}
    client = CloudBaseClient.__new__(CloudBaseClient)

    def fake_submit(server_name: str, zip_bytes: bytes, env_vars: dict[str, str]) -> str:
        captured["server_name"] = server_name
        captured["zip_bytes"] = zip_bytes
        captured["env_vars"] = env_vars
        return "2026-12-04T00:00:00Z"

    client._submit_deploy_sync = fake_submit  # type: ignore[method-assign]
    client._poll_ready_sync = MagicMock(return_value="https://demo.tcloudbase.app")  # type: ignore[method-assign]

    async def run() -> str:
        return await client.deploy_package(uuid.uuid4(), b"zip-bytes")

    # 跳过外网 /api/health 探测，仅校验提交的 env_vars（使用 monkeypatch 风格的轻量替换）
    import httpx

    class _FakeResp:
        status_code = 200

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def get(self, _url: str) -> _FakeResp:
            return _FakeResp()

    orig_async_client = httpx.AsyncClient
    httpx.AsyncClient = _FakeAsyncClient  # type: ignore[misc]
    try:
        url = asyncio.run(run())
    finally:
        httpx.AsyncClient = orig_async_client  # type: ignore[misc]

    assert url == "https://demo.tcloudbase.app"
    assert captured["env_vars"] == {"PORT": "3000", "NODE_ENV": "production"}
    assert "DATABASE_URL" not in captured["env_vars"]  # type: ignore[operator]
