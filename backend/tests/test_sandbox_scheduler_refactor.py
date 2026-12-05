from __future__ import annotations

import asyncio
import io
import tarfile
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import pool, select, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import settings
from app.constants import SANDBOX_SWEEP_JOB_ID
from app.exceptions import BadRequestError, DeployBusyError, RuntimeDeployError
from app.infra.fc import FcPublishedVersion
from app.infra.pg_lock import (
    SANDBOX_SWEEP_ADVISORY_LOCK_KEY,
    PgAdvisoryLocker,
    game_advisory_lock_key,
)
from app.models.deployment import Deployment, DeploymentStatus
from app.models.game import Game
from app.models.user import User
from app.services.agent_run_registry import AgentRunRegistry
from app.services.conversation_service import ConversationService
from app.services.deploy_service import DeployService
from app.services.sandbox_manager import SandboxManager
from app.services.sandbox_scheduler import SandboxScheduler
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
    *,
    sandbox_id: str | None = None,
    sandbox_expires_at: datetime | None = None,
) -> Game:
    user = User(username=f"sbx_test_{uuid.uuid4().hex[:12]}", password_hash="x")
    async with session_factory() as db:
        db.add(user)
        await db.flush()
        created_user_ids.append(user.id)
        game = Game(
            user_id=user.id,
            name="Test Game",
            sandbox_id=sandbox_id,
            sandbox_expires_at=sandbox_expires_at,
        )
        db.add(game)
        await db.commit()
        await db.refresh(game)
        return game


def _make_fake_clients() -> tuple[MagicMock, MagicMock]:
    sandbox_client = MagicMock()
    fake_sandbox = MagicMock()
    fake_sandbox.sandbox_id = "sbx-mock-1"
    sandbox_client.workspace_dir = "/home/user/workspace"
    sandbox_client.connect = AsyncMock(return_value=fake_sandbox)
    sandbox_client.create = AsyncMock(return_value=fake_sandbox)
    sandbox_client.kill = AsyncMock()
    sandbox_client.run_cmd = AsyncMock(return_value="")
    sandbox_client.preview_url = MagicMock(return_value="/sandbox/sbx-mock-1/?dev=1")

    oss_client = MagicMock()
    oss_client.workspace_snapshot_key = MagicMock(
        side_effect=lambda gid: f"snapshots/{gid}/workspace.tar.gz"
    )
    oss_client.deployment_archive_key = MagicMock(
        side_effect=lambda gid, seq: f"deployments/{gid}/v{seq}.zip"
    )
    oss_client.presign_put = AsyncMock(return_value="https://oss.example/put")
    oss_client.put_bytes = AsyncMock()
    oss_client.exists = AsyncMock(return_value=True)
    oss_client.delete_prefix = AsyncMock()
    return sandbox_client, oss_client


def _make_sample_tar_gz() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"console.log('ok');\n"
        info = tarfile.TarInfo("./dist/game.js")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_game_advisory_lock_key_deterministic_and_isolated() -> None:
    gid = uuid.uuid4()
    k1 = game_advisory_lock_key(gid)
    k2 = game_advisory_lock_key(gid)
    assert k1 == k2
    assert isinstance(k1, int)
    assert -(2**63) <= k1 < 2**63
    assert k1 != SANDBOX_SWEEP_ADVISORY_LOCK_KEY
    assert game_advisory_lock_key(uuid.uuid4()) != k1


def test_pg_advisory_locker_mutual_exclusion_and_cleanup() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (engine, _sessions, _uids):
            locker_a = PgAdvisoryLocker(engine)
            locker_b = PgAdvisoryLocker(engine)
            test_key = game_advisory_lock_key(uuid.uuid4())

            # 1. try_lock 互斥抢占，退出上下文后释放
            async with locker_a.try_lock(test_key) as acquired_a:
                assert acquired_a is True
                async with locker_b.try_lock(test_key) as acquired_b:
                    assert acquired_b is False

            async with locker_b.try_lock(test_key) as acquired_b_after:
                assert acquired_b_after is True

            # 2. 阻塞 lock 串行化并发协程，临界区不重叠
            active = 0
            max_active = 0

            async def critical_section() -> None:
                nonlocal active, max_active
                async with locker_a.lock(test_key):
                    active += 1
                    max_active = max(max_active, active)
                    await asyncio.sleep(0.05)
                    active -= 1

            await asyncio.gather(critical_section(), critical_section(), critical_section())
            assert max_active == 1

            # 3. 异常与 CancelledError 取消时自动释放锁
            try:
                async with locker_a.lock(test_key):
                    raise RuntimeError("boom")
            except RuntimeError:
                pass

            async with locker_b.try_lock(test_key) as after_exc:
                assert after_exc is True

            entered = asyncio.Event()

            async def cancellable_holder() -> None:
                async with locker_a.lock(test_key):
                    entered.set()
                    await asyncio.sleep(10)

            holder_task = asyncio.create_task(cancellable_holder())
            await entered.wait()
            holder_task.cancel()
            try:
                await holder_task
            except asyncio.CancelledError:
                pass

            async with locker_b.try_lock(test_key) as after_cancel:
                assert after_cancel is True

    asyncio.run(scenario())


def test_sandbox_scheduler_apscheduler_and_multi_worker_dedup() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (engine, _sessions, _uids):
            locker_a = PgAdvisoryLocker(engine)
            locker_b = PgAdvisoryLocker(engine)

            entered = asyncio.Event()
            release = asyncio.Event()

            async def slow_sweep() -> int:
                entered.set()
                await release.wait()
                return 2

            mgr_a = MagicMock()
            mgr_a.sweep_expired_once = AsyncMock(side_effect=slow_sweep)
            mgr_b = MagicMock()
            mgr_b.sweep_expired_once = AsyncMock(return_value=99)

            sched_a = SandboxScheduler(mgr_a, locker_a, interval_seconds=0.1)
            sched_b = SandboxScheduler(mgr_b, locker_b, interval_seconds=60.0)

            # 并发触发两个 worker 的 run_sweep_job，仅一个获得全局 PG 咨询锁
            job_a = asyncio.create_task(sched_a.run_sweep_job())
            await entered.wait()
            res_b = await sched_b.run_sweep_job()
            assert res_b == 0
            mgr_b.sweep_expired_once.assert_not_awaited()

            release.set()
            res_a = await job_a
            assert res_a == 2
            mgr_a.sweep_expired_once.assert_awaited_once()

            # APScheduler 声明式注册与优雅停机
            mgr_auto = MagicMock()
            auto_ran = asyncio.Event()

            async def quick_sweep() -> int:
                auto_ran.set()
                return 0

            mgr_auto.sweep_expired_once = AsyncMock(side_effect=quick_sweep)
            sched_auto = SandboxScheduler(mgr_auto, locker_a, interval_seconds=0.1)
            sched_auto.start()
            try:
                job = sched_auto.scheduler.get_job(SANDBOX_SWEEP_JOB_ID)
                assert job is not None
                assert isinstance(job.trigger, IntervalTrigger)
                await asyncio.wait_for(auto_ran.wait(), timeout=2.0)
            finally:
                await sched_auto.shutdown()
            assert not sched_auto.scheduler.running

    asyncio.run(scenario())


def test_cross_worker_agent_run_lease_and_cancellation() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (_engine, session_factory, created_user_ids):
            game = await _create_test_game(session_factory, created_user_ids)

            reg_a = AgentRunRegistry(
                session_factory,
                lease_ttl_seconds=0.3,
                heartbeat_interval_seconds=0.05,
            )
            reg_b = AgentRunRegistry(
                session_factory,
                lease_ttl_seconds=0.3,
                heartbeat_interval_seconds=0.05,
            )

            assert await reg_a.is_run_active(game.id) is False
            assert await reg_b.is_run_active(game.id) is False

            # Worker A 抢占运行权，心跳自动续期超过单次租约 TTL 仍保持活跃
            handle_a = await reg_a.try_begin_run(game.id)
            assert handle_a is not None
            await asyncio.sleep(0.4)
            assert await reg_b.is_run_active(game.id) is True
            assert await reg_b.try_begin_run(game.id) is None

            # Worker B 发起跨进程取消，Worker A 心跳轮询感知后触发 cancel_token
            assert await reg_b.cancel_run(game.id) is True
            for _ in range(40):
                if handle_a.cancel_token.cancelled:
                    break
                await asyncio.sleep(0.05)
            assert handle_a.cancel_token.cancelled is True

            # 模拟 Worker A 失联停止心跳且租约过期：Worker B 可重新抢占，A 迟到的 end_run 不误清 B
            entry_a = reg_a._local_runs[game.id]
            entry_a.heartbeat_task.cancel()
            try:
                await entry_a.heartbeat_task
            except asyncio.CancelledError:
                pass
            async with session_factory() as db:
                await db.execute(
                    update(Game)
                    .where(Game.id == game.id)
                    .values(agent_run_expires_at=datetime.now(UTC) - timedelta(seconds=5))
                )
                await db.commit()

            handle_b = await reg_b.try_begin_run(game.id)
            assert handle_b is not None
            assert handle_b.run_id != handle_a.run_id

            await reg_a.end_run(game.id, handle_a.run_id)
            assert await reg_b.is_run_active(game.id) is True

            await reg_b.end_run(game.id, handle_b.run_id)
            assert await reg_a.is_run_active(game.id) is False
            assert await reg_b.cancel_run(game.id) is False

    asyncio.run(scenario())


def test_sandbox_lifecycle_extend_on_active_lock_skip_and_backup_kill() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (engine, session_factory, created_user_ids):
            past = datetime.now(UTC) - timedelta(seconds=30)
            game = await _create_test_game(
                session_factory,
                created_user_ids,
                sandbox_id="sbx-mock-1",
                sandbox_expires_at=past,
            )
            sbx_client, oss_client = _make_fake_clients()
            locker = PgAdvisoryLocker(engine)

            reg_api = AgentRunRegistry(
                session_factory,
                lease_ttl_seconds=30.0,
                heartbeat_interval_seconds=0.5,
            )
            mgr_sweeper = SandboxManager(
                sbx_client,
                oss_client,
                session_factory,
                locker,
            )

            # 1. Agent 在 Worker A 运行中，Worker B 巡检不应销毁沙盒，而是自动顺延 TTL
            handle = await reg_api.try_begin_run(game.id)
            assert handle is not None
            try:
                killed = await mgr_sweeper.expire_and_kill(game.id)
                assert killed is False
                sbx_client.kill.assert_not_awaited()
                async with session_factory() as db:
                    refreshed = await db.get(Game, game.id)
                    assert refreshed is not None
                    assert refreshed.sandbox_id == "sbx-mock-1"
                    assert refreshed.sandbox_expires_at is not None
                    assert refreshed.sandbox_expires_at > datetime.now(UTC)
            finally:
                await reg_api.end_run(game.id, handle.run_id)

            # 将沙盒过期时间调回过去，准备测试锁占用与到期销毁
            async with session_factory() as db:
                await db.execute(
                    update(Game)
                    .where(Game.id == game.id)
                    .values(sandbox_expires_at=datetime.now(UTC) - timedelta(seconds=10))
                )
                await db.commit()

            # 2. 当单游戏 PG 咨询锁被占用时，expire_and_kill 非阻塞跳过
            async with locker.game_lock(game.id):
                assert await mgr_sweeper.expire_and_kill(game.id) is False
            sbx_client.kill.assert_not_awaited()

            # 3. 释放锁且空闲过期时：先备份工作区到 OSS 更新 snapshot_key，再 kill 沙盒并清库
            killed_count = await mgr_sweeper.sweep_expired_once()
            assert killed_count == 1
            sbx_client.run_cmd.assert_awaited_once()
            sbx_client.kill.assert_awaited_once_with("sbx-mock-1")

            async with session_factory() as db:
                final_game = await db.get(Game, game.id)
                assert final_game is not None
                assert final_game.sandbox_id is None
                assert final_game.sandbox_expires_at is None
                assert final_game.snapshot_key == f"snapshots/{game.id}/workspace.tar.gz"

    asyncio.run(scenario())


def test_conversation_service_reads_async_run_state() -> None:
    game_id = uuid.uuid4()
    run_registry = MagicMock()
    run_registry.is_run_active = AsyncMock(return_value=True)
    svc = ConversationService(MagicMock(), run_registry)

    assert asyncio.run(svc.is_game_running(game_id)) is True
    run_registry.is_run_active.assert_awaited_once_with(game_id)


def test_deploy_service_precheck_single_build_and_concurrent_lock() -> None:
    async def scenario() -> None:
        async with _isolated_db() as (engine, session_factory, created_user_ids):
            game = await _create_test_game(session_factory, created_user_ids, sandbox_id="sbx-mock-1")
            sbx_client, oss_client = _make_fake_clients()
            sbx_client.read_file_bytes = AsyncMock(return_value=_make_sample_tar_gz())
            locker = PgAdvisoryLocker(engine)
            mgr = SandboxManager(sbx_client, oss_client, session_factory, locker)

            deploy_gate = asyncio.Event()

            async def fake_publish_version(gid: uuid.UUID, _oss_key: str) -> FcPublishedVersion:
                await deploy_gate.wait()
                return FcPublishedVersion(
                    function_name=f"g-{game_sid(gid)}",
                    version_id="1",
                    url="https://g-mock-1.cn-beijing.fcapp.run",
                    runtime_host="g-mock-1.cn-beijing.fcapp.run",
                )

            fc_client = MagicMock()
            fc_client.publish_version = AsyncMock(side_effect=fake_publish_version)

            svc = DeployService(mgr, sbx_client, oss_client, fc_client, session_factory, locker)
            svc._check_version_health = AsyncMock(return_value=None)  # type: ignore[method-assign]

            # 1. precheck_build=True 时只唤醒一次、构建一次、迁移一次、打包读取一次，后台任务不再重复构建
            dep = await svc.trigger_deploy(game.id, precheck_build=True)
            assert dep.seq == 1
            assert dep.status == DeploymentStatus.DEPLOYING

            # 并发再次触发应返回 409 DeployBusyError，而不产生重复记录或主键冲突
            with pytest.raises(DeployBusyError, match="版本 v1 正在部署中"):
                await svc.trigger_deploy(game.id, precheck_build=False)

            deploy_gate.set()
            await asyncio.gather(*list(svc._tasks))

            # start-dev(1) + npm run build(1) + npm run db:migrate(1) + deploy tar pack(1) + rm -f(1)
            build_calls = [
                c for c in sbx_client.run_cmd.await_args_list if "npm run build" in c.args[1]
            ]
            migrate_calls = [
                c for c in sbx_client.run_cmd.await_args_list if "npm run db:migrate" in c.args[1]
            ]
            assert len(build_calls) == 1
            assert len(migrate_calls) == 1
            sbx_client.read_file_bytes.assert_awaited_once()
            fc_client.publish_version.assert_awaited_once()
            svc._check_version_health.assert_awaited_once_with(
                "https://g-mock-1.cn-beijing.fcapp.run"
            )

            expected_public_url = f"https://{game_sid(game.id)}.{settings.play_domain}"
            async with session_factory() as db:
                deps = (
                    await db.scalars(select(Deployment).where(Deployment.game_id == game.id))
                ).all()
                assert len(deps) == 1
                assert deps[0].status == DeploymentStatus.DEPLOYED
                assert deps[0].url == expected_public_url
                assert deps[0].fc_version == "1"
                assert deps[0].runtime_host == "g-mock-1.cn-beijing.fcapp.run"
                refreshed_game = await db.get(Game, game.id)
                assert refreshed_game is not None
                assert refreshed_game.runtime_host == "g-mock-1.cn-beijing.fcapp.run"
                assert refreshed_game.public_url == expected_public_url

            # 2. v2 健康检查失败时不应修改 Game.runtime_host，v1 仍保持生效
            fc_client.publish_version = AsyncMock(
                return_value=FcPublishedVersion(
                    function_name=f"g-{game_sid(game.id)}",
                    version_id="2",
                    url="https://g-mock-2.cn-beijing.fcapp.run",
                    runtime_host="g-mock-2.cn-beijing.fcapp.run",
                )
            )
            svc._check_version_health = AsyncMock(  # type: ignore[method-assign]
                side_effect=RuntimeDeployError("健康检查失败")
            )
            dep2 = await svc.trigger_deploy(game.id, precheck_build=False)
            await asyncio.gather(*list(svc._tasks))
            assert await svc.resolve_runtime_host(game_sid(game.id)) == "g-mock-1.cn-beijing.fcapp.run"

            listed = await svc.list_deployments(game.id)
            assert [d.seq for d in listed] == [2, 1]
            assert listed[0].status == DeploymentStatus.FAILED
            assert listed[1].is_active is True  # type: ignore[attr-defined]

            # 切换到 FAILED 版本应被拒绝
            with pytest.raises(BadRequestError):
                await svc.activate_deployment(game.id, dep2.id)

            # 发布 v3 成功后再回滚激活 v1
            fc_client.publish_version = AsyncMock(
                return_value=FcPublishedVersion(
                    function_name=f"g-{game_sid(game.id)}",
                    version_id="3",
                    url="https://g-mock-3.cn-beijing.fcapp.run",
                    runtime_host="g-mock-3.cn-beijing.fcapp.run",
                )
            )
            svc._check_version_health = AsyncMock(return_value=None)  # type: ignore[method-assign]
            await svc.trigger_deploy(game.id, precheck_build=False)
            await asyncio.gather(*list(svc._tasks))
            assert await svc.resolve_runtime_host(game_sid(game.id)) == "g-mock-3.cn-beijing.fcapp.run"

            activated = await svc.activate_deployment(game.id, dep.id)
            assert activated.is_active is True  # type: ignore[attr-defined]
            assert await svc.resolve_runtime_host(game_sid(game.id)) == "g-mock-1.cn-beijing.fcapp.run"

    asyncio.run(scenario())
