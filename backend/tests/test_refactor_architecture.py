from __future__ import annotations

import ast
import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.constants import (
    AUTO_CONVERSATION_TITLE_MAX_LENGTH,
    INITIAL_CONVERSATION_TITLE,
    SANDBOX_PROXY_SHIM_MARKER,
    VERCEL_AI_SDK_VERSION,
)
from app.deps import (
    get_auth_service,
    get_chat_service,
    get_current_user,
    get_deploy_service,
    get_game_service,
    get_sandbox_proxy_service,
)
from app.exceptions import (
    AppError,
    BadGatewayError,
    BadRequestError,
    CloudBaseError,
    ConflictError,
    DeployBusyError,
    GameDbProvisionError,
    NotFoundError,
    SandboxInfraError,
    ServiceUnavailableError,
    UnauthorizedError,
    UnprocessableError,
)
from app.main import app
from app.models import Base
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService
from app.services.game_db_service import GameDbService
from app.services.game_service import GameService
from app.services.sandbox_proxy_service import SandboxProxyService

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def _fake_user() -> MagicMock:
    user = MagicMock()
    user.id = uuid.uuid4()
    user.username = "tester"
    return user


def test_app_error_handler_maps_domain_exceptions_to_http_responses() -> None:
    client = TestClient(app)
    fake_user = _fake_user()
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        mock_auth = MagicMock()
        mock_auth.register = AsyncMock(side_effect=BadRequestError("该用户名已被注册"))
        mock_auth.login = AsyncMock(side_effect=UnauthorizedError("用户名或密码错误"))
        app.dependency_overrides[get_auth_service] = lambda: mock_auth

        res = client.post("/api/auth/register", json={"username": "alice", "password": "secret"})
        assert res.status_code == 400
        assert res.json() == {"detail": "该用户名已被注册"}

        res = client.post("/api/auth/login", json={"username": "alice", "password": "wrong"})
        assert res.status_code == 401
        assert res.json() == {"detail": "用户名或密码错误"}

        mock_game = MagicMock()
        mock_game.get_game = AsyncMock(side_effect=NotFoundError("游戏项目不存在"))
        mock_game.open_sandbox = AsyncMock(side_effect=SandboxInfraError("沙盒不可用"))
        mock_game.provision_database = AsyncMock(
            side_effect=GameDbProvisionError("数据库开通失败: timeout")
        )
        app.dependency_overrides[get_game_service] = lambda: mock_game

        gid = uuid.uuid4()
        res = client.get(f"/api/games/{gid}")
        assert res.status_code == 404
        assert res.json() == {"detail": "游戏项目不存在"}

        res = client.post(f"/api/games/{gid}/open")
        assert res.status_code == 503
        assert res.json() == {"detail": "沙盒不可用"}

        res = client.post(f"/api/games/{gid}/database")
        assert res.status_code == 502
        assert res.json() == {"detail": "数据库开通失败: timeout"}

        mock_deploy = MagicMock()
        mock_deploy.trigger_user_deploy = AsyncMock(
            side_effect=DeployBusyError("版本 v1 正在部署中，请稍候查看进度")
        )
        app.dependency_overrides[get_deploy_service] = lambda: mock_deploy

        res = client.post(f"/api/games/{gid}/deployments")
        assert res.status_code == 409
        assert res.json() == {"detail": "版本 v1 正在部署中，请稍候查看进度"}

        mock_chat = MagicMock()
        mock_chat.stream_chat = AsyncMock(side_effect=UnprocessableError("协议字段无效"))
        app.dependency_overrides[get_chat_service] = lambda: mock_chat

        res = client.post("/api/chat", json={"id": str(uuid.uuid4())})
        assert res.status_code == 422
        assert res.json() == {"detail": "协议字段无效"}
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("exc", "expected_status"),
    [
        (AppError("generic"), 500),
        (BadRequestError("bad"), 400),
        (UnauthorizedError("unauth"), 401),
        (NotFoundError("missing"), 404),
        (ConflictError("conflict"), 409),
        (UnprocessableError("unproc"), 422),
        (BadGatewayError("badgw"), 502),
        (ServiceUnavailableError("unavail"), 503),
        (DeployBusyError("busy"), 409),
        (SandboxInfraError("sbx"), 503),
        (CloudBaseError("cb"), 502),
        (GameDbProvisionError("pg"), 502),
    ],
)
def test_exception_hierarchy_status_codes(exc: AppError, expected_status: int) -> None:
    assert exc.status_code == expected_status
    assert isinstance(exc, AppError)


def test_auth_service_password_and_session_token(monkeypatch: pytest.MonkeyPatch) -> None:
    auth = AuthService(session_factory=MagicMock())
    hashed = auth.hash_password("my-secret-pw")
    assert hashed != "my-secret-pw"
    assert auth.verify_password("my-secret-pw", hashed) is True
    assert auth.verify_password("wrong-pw", hashed) is False

    uid = uuid.uuid4()
    now = 1_700_000_000
    monkeypatch.setattr(time, "time", lambda: now)
    token = auth.create_session_token(uid)
    assert auth.verify_session_token(token) == uid

    # 篡改签名或格式错误应拒绝
    assert auth.verify_session_token(token[:-2] + "AA") is None
    assert auth.verify_session_token("not-base64!") is None

    # 超过 TTL 后应判定过期
    monkeypatch.setattr(time, "time", lambda: now + 10_000_000)
    assert auth.verify_session_token(token) is None


def test_sandbox_proxy_service_validation_headers_and_shim() -> None:
    proxy = SandboxProxyService()

    upstream = proxy.validate_sandbox_id("sbx-abc123")
    assert upstream.startswith("https://")
    assert "sbx-abc123" in upstream

    with pytest.raises(BadRequestError, match="非法沙盒 ID"):
        proxy.validate_sandbox_id("../etc/passwd")

    assert proxy.build_slash_redirect_url("sbx-abc123", "") == "/sandbox/sbx-abc123/"
    assert proxy.build_slash_redirect_url("sbx-abc123", "dev=1") == "/sandbox/sbx-abc123/?dev=1"

    req_headers = proxy.filter_request_headers(
        {
            "Host": "example.com",
            "Content-Length": "12",
            "Accept-Encoding": "gzip, br",
            "Connection": "keep-alive",
            "X-Custom": "ok",
        }
    )
    assert req_headers == {"X-Custom": "ok", "Accept-Encoding": "identity"}

    resp_headers = proxy.filter_response_headers(
        {
            "Content-Security-Policy": "default-src 'none'",
            "Content-Length": "99",
            "Content-Type": "text/html",
        },
        is_sse=True,
    )
    assert resp_headers == {
        "Content-Type": "text/html",
        "Cache-Control": "no-cache",
        "Content-Disposition": "inline",
    }

    raw_html = '<html><head><title>G</title></head><body><script src="/dist/game.js"></script></body></html>'
    injected = proxy.inject_html_shim(raw_html, "sbx-abc123")
    assert '<base href="/sandbox/sbx-abc123/" />' in injected
    assert SANDBOX_PROXY_SHIM_MARKER in injected
    assert 'src="./dist/game.js"' in injected
    # 二次注入应保持幂等
    assert proxy.inject_html_shim(injected, "sbx-abc123") == injected


def test_sandbox_proxy_route_redirect_and_invalid_id() -> None:
    client = TestClient(app)
    app.dependency_overrides[get_sandbox_proxy_service] = lambda: SandboxProxyService()
    try:
        bad = client.get("/sandbox/invalid_id!", follow_redirects=False)
        assert bad.status_code == 400
        assert bad.json() == {"detail": "非法沙盒 ID"}

        redir = client.get("/sandbox/sbx-abc123?dev=1", follow_redirects=False)
        assert redir.status_code == 307
        assert redir.headers["location"] == "/sandbox/sbx-abc123/?dev=1"
    finally:
        app.dependency_overrides.clear()


def test_chat_service_helpers() -> None:
    assert ChatService.extract_latest_user_text({}) is None
    assert ChatService.extract_latest_user_text({"messages": "invalid"}) is None
    assert (
        ChatService.extract_latest_user_text(
            {
                "messages": [
                    {"role": "user", "parts": [{"type": "text", "text": "旧问题"}]},
                    {"role": "assistant", "parts": [{"type": "text", "text": "回复"}]},
                    {"role": "user", "parts": [{"type": "text", "text": "  新需求  "}]},
                ]
            }
        )
        == "新需求"
    )
    assert (
        ChatService.extract_latest_user_text(
            {"messages": [{"role": "user", "parts": [{"type": "text", "text": "   "}]}]}
        )
        is None
    )

    conv_id = uuid.uuid4()
    assert ChatService.parse_conversation_id({"id": str(conv_id)}) == conv_id
    with pytest.raises(BadRequestError, match="缺少合法会话 ID"):
        ChatService.parse_conversation_id({"id": "not-a-uuid"})
    assert VERCEL_AI_SDK_VERSION == 6


def test_architecture_layer_boundaries() -> None:
    # constants.py 和 exceptions.py 不应依赖 app.* 其他模块
    for filename in ("constants.py", "exceptions.py"):
        tree = ast.parse((APP_DIR / filename).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith("app"), (
                    f"{filename} 不应导入 {node.module}"
                )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("app"), (
                        f"{filename} 不应导入 {alias.name}"
                    )

    # API 层不应直接导入 sqlalchemy、models、infra、agent 或跨路由模块
    forbidden_prefixes = ("sqlalchemy", "app.models", "app.infra", "app.agent")
    for api_file in sorted((APP_DIR / "api").glob("*.py")):
        if api_file.name in {"__init__.py", "router.py"}:
            continue
        tree = ast.parse(api_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"{api_file.name} 违规导入底层模块 {node.module}"
                )
                assert not node.module.startswith("app.api"), (
                    f"{api_file.name} 不应跨路由导入 {node.module}"
                )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"{api_file.name} 违规导入底层模块 {alias.name}"
                    )


def test_openapi_routes_and_orm_metadata_contract() -> None:
    paths = {p: sorted(m.keys()) for p, m in app.openapi()["paths"].items()}
    assert paths == {
        "/api/auth/login": ["post"],
        "/api/auth/logout": ["post"],
        "/api/auth/me": ["get"],
        "/api/auth/register": ["post"],
        "/api/chat": ["post"],
        "/api/conversations/{conversation_id}": ["delete", "get"],
        "/api/conversations/{conversation_id}/cancel": ["post"],
        "/api/games": ["get", "post"],
        "/api/games/{game_id}": ["delete", "get"],
        "/api/games/{game_id}/conversations": ["get", "post"],
        "/api/games/{game_id}/database": ["post"],
        "/api/games/{game_id}/deployments": ["get", "post"],
        "/api/games/{game_id}/heartbeat": ["post"],
        "/api/games/{game_id}/open": ["post"],
        "/api/health": ["get"],
        "/sandbox/{sandbox_id}": ["get", "head"],
        "/sandbox/{sandbox_id}/{path}": [
            "delete",
            "get",
            "head",
            "options",
            "patch",
            "post",
            "put",
        ],
    }

    assert set(Base.metadata.tables.keys()) == {
        "users",
        "games",
        "conversations",
        "deployments",
    }
    deployments_status_col = Base.metadata.tables["deployments"].columns["status"]
    assert str(deployments_status_col.type) == "VARCHAR(32)"
    assert deployments_status_col.nullable is False


class _SessionCtx:
    def __init__(self, session: AsyncMock) -> None:
        self._session = session

    async def __aenter__(self) -> AsyncMock:
        return self._session

    async def __aexit__(self, *_args: object) -> None:
        return None


def _make_session_factory(session: AsyncMock) -> MagicMock:
    return MagicMock(return_value=_SessionCtx(session))


def test_service_business_rules_with_mocked_sessions() -> None:
    user_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    game_id = uuid.uuid4()
    conv_id = uuid.uuid4()

    # 1. AuthService 认证异常分支
    auth_db = AsyncMock()
    auth_db.scalar = AsyncMock(return_value=MagicMock())
    auth_svc = AuthService(_make_session_factory(auth_db))
    with pytest.raises(BadRequestError, match="该用户名已被注册"):
        asyncio.run(auth_svc.register("taken", "password123"))

    with pytest.raises(UnauthorizedError, match="未登录或会话已过期"):
        asyncio.run(auth_svc.get_authenticated_user(None))

    # 2. GameService 归属校验与删除编排
    game_obj = MagicMock(
        id=game_id,
        user_id=user_id,
        name="demo",
        sandbox_id="sbx-1",
        sandbox_expires_at=None,
        snapshot_key=None,
        db_url=None,
        public_url=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    game_db = AsyncMock()
    game_db.get = AsyncMock(return_value=game_obj)
    sandbox_mgr = MagicMock()
    sandbox_mgr.cleanup_game = AsyncMock()
    game_svc = GameService(_make_session_factory(game_db), sandbox_mgr, MagicMock())

    with pytest.raises(NotFoundError, match="游戏项目不存在"):
        asyncio.run(game_svc.get_owned_game(game_id, other_user_id))

    asyncio.run(game_svc.delete_game(game_id, user_id))
    sandbox_mgr.cleanup_game.assert_awaited_once_with(game_id, "sbx-1")
    game_db.delete.assert_awaited_once_with(game_obj)
    game_db.commit.assert_awaited_once()

    # 3. ConversationService 删除保底与首条消息自动命名
    conv_obj = MagicMock(
        id=conv_id,
        game_id=game_id,
        user_id=user_id,
        title=INITIAL_CONVERSATION_TITLE,
        messages=[],
    )
    conv_db = AsyncMock()
    conv_db.get = AsyncMock(return_value=conv_obj)
    conv_db.scalar = AsyncMock(return_value=1)
    conv_svc = ConversationService(_make_session_factory(conv_db), game_svc, sandbox_mgr)

    with pytest.raises(BadRequestError, match="至少保留一个会话"):
        asyncio.run(conv_svc.delete_conversation(conv_id, user_id))

    long_prompt = "A" * (AUTO_CONVERSATION_TITLE_MAX_LENGTH + 10)
    updated_conv = asyncio.run(conv_svc.prepare_for_chat(conv_id, user_id, long_prompt))
    assert updated_conv.title == "A" * AUTO_CONVERSATION_TITLE_MAX_LENGTH
    conv_db.commit.assert_awaited()

    # 4. GameDbService 包装开通异常为 502 GameDbProvisionError
    pg_db = AsyncMock()
    pg_db.get = AsyncMock(return_value=MagicMock(id=game_id, db_url=None))
    game_pg = MagicMock()
    game_pg.provision_database = AsyncMock(side_effect=RuntimeError("pg down"))
    mock_locker = MagicMock()

    @asynccontextmanager
    async def _noop_lock(_game_id: uuid.UUID) -> AsyncIterator[None]:
        yield

    mock_locker.game_db_lock = _noop_lock
    game_db_svc = GameDbService(game_pg, _make_session_factory(pg_db), mock_locker)
    with pytest.raises(GameDbProvisionError, match="数据库开通失败: pg down"):
        asyncio.run(game_db_svc.ensure_database_url(game_id))

    # 5. DeployService 启动中断部署恢复与鉴权透传
    dep_db = AsyncMock()
    dep_svc = DeployService(
        sandbox_mgr,
        MagicMock(),
        MagicMock(),
        _make_session_factory(dep_db),
        game_svc,
    )
    asyncio.run(dep_svc.fail_interrupted_deployments())
    dep_db.execute.assert_awaited_once()
    dep_db.commit.assert_awaited_once()
