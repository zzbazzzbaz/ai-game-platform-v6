from __future__ import annotations

import ast
import asyncio
import inspect
import io
import re
import tarfile
import time
import uuid
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.constants import (
    AUTO_CONVERSATION_TITLE_MAX_LENGTH,
    INITIAL_CONVERSATION_TITLE,
    VERCEL_AI_SDK_VERSION,
)
from app.deps import (
    get_auth_service,
    get_chat_service,
    get_current_user,
    get_deploy_service,
    get_game_db_service,
    get_game_service,
    get_sandbox_manager,
    get_sandbox_proxy_service,
)
from app.exceptions import (
    AppError,
    BadGatewayError,
    BadRequestError,
    ConflictError,
    DeployBusyError,
    GameDbProvisionError,
    NotFoundError,
    RuntimeDeployError,
    SandboxInfraError,
    ServiceUnavailableError,
    UnauthorizedError,
    UnprocessableError,
)
from app.infra.fc import FcClient, FcPublishedVersion
from app.infra.sandbox import SandboxClient
from app.main import app
from app.models import Base
from app.schemas.auth import AuthRequest
from app.schemas.conversation import ConversationCreate
from app.schemas.game import GameCreate
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService, _tar_gz_to_zip
from app.services.game_db_service import GameDbService
from app.services.game_service import GameService
from app.services.sandbox_proxy_service import (
    SANDBOX_PROXY_SHIM_MARKER,
    SandboxProxyService,
)
from app.utils.async_stream import run_detached_stream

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

        gid = uuid.uuid4()
        fake_game = MagicMock(id=gid, user_id=fake_user.id)
        mock_game = MagicMock()
        mock_game.get_game = AsyncMock(side_effect=NotFoundError("游戏项目不存在"))
        mock_game.get_owned_game = AsyncMock(return_value=fake_game)
        app.dependency_overrides[get_game_service] = lambda: mock_game

        res = client.get(f"/api/games/{gid}")
        assert res.status_code == 404
        assert res.json() == {"detail": "游戏项目不存在"}

        mock_sbx = MagicMock()
        mock_sbx.ensure = AsyncMock(side_effect=SandboxInfraError("沙盒不可用"))
        app.dependency_overrides[get_sandbox_manager] = lambda: mock_sbx

        res = client.post(f"/api/games/{gid}/open")
        assert res.status_code == 503
        assert res.json() == {"detail": "沙盒不可用"}

        mock_game_db = MagicMock()
        mock_game_db.ensure_database_url = AsyncMock(
            side_effect=GameDbProvisionError("数据库开通失败: timeout")
        )
        app.dependency_overrides[get_game_db_service] = lambda: mock_game_db

        res = client.post(f"/api/games/{gid}/database")
        assert res.status_code == 502
        assert res.json() == {"detail": "数据库开通失败: timeout"}

        mock_deploy = MagicMock()
        mock_deploy.trigger_deploy = AsyncMock(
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
        (RuntimeDeployError("fc"), 502),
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

    proxy.validate_sandbox_id("sbx-abc123")
    upstream = proxy.build_upstream_url("sbx-abc123")
    assert upstream.startswith("https://")
    assert "sbx-abc123" in upstream

    with pytest.raises(BadRequestError, match="非法沙盒 ID"):
        proxy.validate_sandbox_id("../etc/passwd")
    with pytest.raises(BadRequestError, match="非法沙盒 ID"):
        proxy.build_upstream_url("../etc/passwd")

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
    assert ChatService.parse_json_body(b'{"id": "1"}') == {"id": "1"}
    with pytest.raises(BadRequestError, match="非法 JSON"):
        ChatService.parse_json_body(b"not-json")
    with pytest.raises(BadRequestError, match="非法 JSON"):
        ChatService.parse_json_body(b"[1, 2, 3]")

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


def _imported_modules(file_path: Path) -> list[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
    return modules


def test_architecture_layer_boundaries() -> None:
    # constants.py 和 exceptions.py 不应依赖 app.* 其他模块
    for filename in ("constants.py", "exceptions.py"):
        for mod in _imported_modules(APP_DIR / filename):
            assert not mod.startswith("app"), f"{filename} 不应导入 {mod}"

    # utils/*.py 不应依赖领域/基础设施/路由层
    utils_forbidden = ("app.models", "app.services", "app.infra", "app.api", "app.schemas", "app.agent")
    for util_file in sorted((APP_DIR / "utils").glob("*.py")):
        for mod in _imported_modules(util_file):
            assert not mod.startswith(utils_forbidden), f"{util_file.name} 违规导入 {mod}"

    # infra/*.py 不应依赖上层模块或同级 infra 模块
    infra_forbidden = ("app.services", "app.api", "app.schemas", "app.models", "app.infra")
    for infra_file in sorted((APP_DIR / "infra").glob("*.py")):
        if infra_file.name == "__init__.py":
            continue
        for mod in _imported_modules(infra_file):
            assert not mod.startswith(infra_forbidden), f"{infra_file.name} 违规导入 {mod}"

    # services/*.py 不应依赖 fastapi、api 路由层或 schema DTO
    services_forbidden = ("fastapi", "app.api", "app.schemas")
    for svc_file in sorted((APP_DIR / "services").glob("*.py")):
        if svc_file.name == "__init__.py":
            continue
        for mod in _imported_modules(svc_file):
            assert not mod.startswith(services_forbidden), f"{svc_file.name} 违规导入 {mod}"

    # API 层不应直接导入 sqlalchemy、models、infra、agent 或跨路由模块
    api_forbidden = ("sqlalchemy", "app.models", "app.infra", "app.agent", "app.api")
    for api_file in sorted((APP_DIR / "api").glob("*.py")):
        if api_file.name in {"__init__.py", "router.py"}:
            continue
        for mod in _imported_modules(api_file):
            assert not mod.startswith(api_forbidden), f"{api_file.name} 违规导入底层模块 {mod}"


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
        "/api/games/{game_id}": ["get"],
        "/api/games/{game_id}/conversations": ["get", "post"],
        "/api/games/{game_id}/database": ["post"],
        "/api/games/{game_id}/deployments": ["get", "post"],
        "/api/games/{game_id}/deployments/{deployment_id}/activate": ["post"],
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


def test_all_api_route_path_params_present_in_function_signatures() -> None:
    param_pattern = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::[^}]+)?\}")
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path_params = param_pattern.findall(route.path)
        sig_params = inspect.signature(route.endpoint).parameters
        for param_name in path_params:
            assert param_name in sig_params, (
                f"{route.path} ({route.endpoint.__name__}) 缺少路径参数形参 {param_name}"
            )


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

    # 2. GameService 归属校验（已移除删除游戏功能）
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
    game_svc = GameService(_make_session_factory(game_db))

    with pytest.raises(NotFoundError, match="游戏项目不存在"):
        asyncio.run(game_svc.get_owned_game(game_id, other_user_id))
    assert not hasattr(game_svc, "delete_game")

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
    conv_svc = ConversationService(_make_session_factory(conv_db), MagicMock())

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

    # 5. DeployService 启动中断部署恢复
    dep_db = AsyncMock()
    dep_svc = DeployService(
        sandbox_mgr,
        MagicMock(),
        MagicMock(),
        MagicMock(),
        _make_session_factory(dep_db),
        MagicMock(),
    )
    asyncio.run(dep_svc.fail_interrupted_deployments())
    dep_db.execute.assert_awaited_once()
    dep_db.commit.assert_awaited_once()


def test_tar_gz_to_zip_preserves_dotfiles() -> None:
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w:gz") as tar:
        dir_info = tarfile.TarInfo("./src")
        dir_info.type = tarfile.DIRTYPE
        tar.addfile(dir_info)

        files = {
            "./.dockerignore": b"node_modules\n",
            "./.npmrc": b"registry=https://registry.npmjs.org\n",
            "./Dockerfile": b"FROM node:22\n",
            "./src/.keep": b"",
        }
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    zip_bytes = _tar_gz_to_zip(tar_buf.getvalue())
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        assert sorted(zf.namelist()) == [".dockerignore", ".npmrc", "Dockerfile", "src/.keep"]
        assert zf.read(".dockerignore") == b"node_modules\n"
        assert zf.read(".npmrc") == b"registry=https://registry.npmjs.org\n"


def test_sandbox_client_run_cmd_excludes_stderr_on_success_and_reads_bytes() -> None:
    client = SandboxClient.__new__(SandboxClient)
    sandbox = MagicMock()

    ok_res = MagicMock(exit_code=0, stdout="clean-stdout\n", stderr="tar: warning\n")
    sandbox.commands.run = AsyncMock(return_value=ok_res)
    out = asyncio.run(client.run_cmd(sandbox, "tar ..."))
    assert out == "clean-stdout\n"

    err_res = MagicMock(exit_code=2, stdout="out-part ", stderr="err-part")
    sandbox.commands.run = AsyncMock(return_value=err_res)
    with pytest.raises(SandboxInfraError, match="沙盒命令退出码 2: out-part err-part"):
        asyncio.run(client.run_cmd(sandbox, "bad-cmd"))

    sandbox.files.read = AsyncMock(return_value=bytearray(b"\x1f\x8bzip-data"))
    raw = asyncio.run(client.read_file_bytes(sandbox, "/tmp/a.tar.gz"))
    assert raw == b"\x1f\x8bzip-data"
    assert isinstance(raw, bytes)

    sandbox.files.read = AsyncMock(side_effect=RuntimeError("no file"))
    with pytest.raises(SandboxInfraError, match="读取沙盒文件失败"):
        asyncio.run(client.read_file_bytes(sandbox, "/tmp/missing.tar.gz"))


def test_fc_client_publish_version_create_update_and_trigger_conflict() -> None:
    from Tea.exceptions import TeaException

    gid = uuid.uuid4()

    def _make_mock_fc_client() -> tuple[FcClient, MagicMock]:
        client = FcClient.__new__(FcClient)
        client._sem = asyncio.Semaphore(5)
        raw = MagicMock()
        client._client = raw
        return client, raw

    # 1. 首次创建函数 + 设置实例上限 + 发布版本 + 创建触发器
    fc1, raw1 = _make_mock_fc_client()
    raw1.get_function.side_effect = TeaException(
        {"code": "FunctionNotFound", "message": "not found", "data": {"statusCode": 404}}
    )
    pub_body = MagicMock(version_id="1")
    pub_body.to_map.return_value = {"versionId": "1"}
    raw1.publish_function_version.return_value = MagicMock(body=pub_body)
    trig_body = MagicMock()
    trig_body.to_map.return_value = {
        "httpTrigger": {"urlInternet": "https://g-demo-abc.cn-beijing.fcapp.run"}
    }
    raw1.create_trigger.return_value = MagicMock(body=trig_body)

    res1 = asyncio.run(fc1.publish_version(gid, "prefix/v1.zip"))
    assert res1 == FcPublishedVersion(
        function_name=fc1.function_name(gid),
        version_id="1",
        url="https://g-demo-abc.cn-beijing.fcapp.run",
        runtime_host="g-demo-abc.cn-beijing.fcapp.run",
    )
    raw1.create_function.assert_called_once()
    raw1.update_function.assert_not_called()
    raw1.put_concurrency_config.assert_called_once()

    # 2. 已存在函数 -> UpdateFunction；CreateTrigger 409 时回退 GetTrigger
    fc2, raw2 = _make_mock_fc_client()
    raw2.get_function.return_value = MagicMock()
    pub_body2 = MagicMock(version_id="2")
    pub_body2.to_map.return_value = {"versionId": "2"}
    raw2.publish_function_version.return_value = MagicMock(body=pub_body2)
    raw2.create_trigger.side_effect = TeaException(
        {"code": "TriggerAlreadyExists", "message": "exists", "data": {"statusCode": 409}}
    )
    get_trig_body = MagicMock()
    get_trig_body.to_map.return_value = {
        "httpTrigger": {"urlInternet": "https://g-demo-def.cn-beijing.fcapp.run"}
    }
    raw2.get_trigger.return_value = MagicMock(body=get_trig_body)

    res2 = asyncio.run(fc2.publish_version(gid, "prefix/v2.zip"))
    assert res2.version_id == "2"
    assert res2.runtime_host == "g-demo-def.cn-beijing.fcapp.run"
    raw2.create_function.assert_not_called()
    raw2.update_function.assert_called_once()
    raw2.get_trigger.assert_called_once_with(fc2.function_name(gid), "v-2")


def test_fc_health_check_and_internal_play_resolve(monkeypatch: pytest.MonkeyPatch) -> None:
    svc = DeployService(
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
        MagicMock(),
    )

    class _FailResp:
        status_code = 503

    class _FailAsyncClient:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FailAsyncClient:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def get(self, _url: str, headers: dict[str, str] | None = None) -> _FailResp:
            assert headers is not None
            return _FailResp()

    monkeypatch.setattr("app.services.deploy_service.DEPLOY_HEALTHCHECK_INTERVAL_SECONDS", 0)
    monkeypatch.setattr("app.config.settings.fc_healthcheck_timeout_seconds", 0)
    monkeypatch.setattr(httpx, "AsyncClient", _FailAsyncClient)

    with pytest.raises(RuntimeDeployError, match="HTTP 503"):
        asyncio.run(svc._check_version_health("https://g-demo-abc.cn-beijing.fcapp.run"))

    # 内部网关解析路由：存在返回 200 + X-Fc-Host，不存在返回 403
    client = TestClient(app)
    mock_deploy = MagicMock()
    mock_deploy.resolve_runtime_host = AsyncMock(
        side_effect=lambda sid: "g-ok.cn-beijing.fcapp.run" if sid == "a" * 32 else None
    )
    app.dependency_overrides[get_deploy_service] = lambda: mock_deploy
    try:
        ok_res = client.get(f"/api/internal/play/resolve?sid={'a' * 32}")
        assert ok_res.status_code == 200
        assert ok_res.headers["x-fc-host"] == "g-ok.cn-beijing.fcapp.run"

        miss_res = client.get(f"/api/internal/play/resolve?sid={'b' * 32}")
        assert miss_res.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_run_detached_stream_completes_producer_on_early_disconnect() -> None:
    async def scenario() -> None:
        task_set: set[asyncio.Task[None]] = set()
        producer_finished = asyncio.Event()

        async def producer(emit: AsyncMock) -> None:
            await emit("chunk-1")
            await asyncio.sleep(0.05)
            await emit("chunk-2")
            producer_finished.set()

        stream = run_detached_stream(producer, task_set=task_set)
        received: list[str] = []
        async for item in stream:
            received.append(item)
            break  # 模拟客户端断开

        assert received == ["chunk-1"]
        await asyncio.wait_for(producer_finished.wait(), timeout=1.0)
        await asyncio.sleep(0)
        assert not task_set

    asyncio.run(scenario())


def test_input_schemas_strip_whitespace_and_reject_blank() -> None:
    auth = AuthRequest(username="  alice  ", password="secret")
    assert auth.username == "alice"
    with pytest.raises(ValidationError):
        AuthRequest(username="   ", password="secret")

    game = GameCreate(name="  My Game  ")
    assert game.name == "My Game"
    with pytest.raises(ValidationError):
        GameCreate(name="   ")

    conv = ConversationCreate(title="  第一轮  ")
    assert conv.title == "第一轮"
    with pytest.raises(ValidationError):
        ConversationCreate(title="   ")


def test_repair_dangling_tool_calls_prevents_approval_requested_state() -> None:
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        ToolCallPart,
        ToolReturnPart,
        UserPromptPart,
    )
    from pydantic_ai.ui.vercel_ai import VercelAIAdapter

    raw_msgs = [
        ModelRequest(parts=[UserPromptPart(content="hi")]),
        ModelResponse(parts=[ToolCallPart(tool_name="shell", args={"command": "ls"}, tool_call_id="c1")]),
    ]
    repaired = ConversationService.repair_dangling_tool_calls(raw_msgs)
    assert len(repaired) == 3
    last_req = repaired[-1]
    assert isinstance(last_req, ModelRequest)
    assert isinstance(last_req.parts[0], ToolReturnPart)
    assert last_req.parts[0].outcome == "interrupted"

    dumped = VercelAIAdapter.dump_messages(repaired, sdk_version=VERCEL_AI_SDK_VERSION)
    ui_json = [m.model_dump(mode="json", by_alias=True, exclude_none=True) for m in dumped]
    tool_part = ui_json[1]["parts"][0]
    assert tool_part["state"] == "output-available"
