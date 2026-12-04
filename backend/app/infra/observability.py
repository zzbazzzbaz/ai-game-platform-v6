from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langfuse import Langfuse, get_client, propagate_attributes
from pydantic_ai import Agent

from app.config import settings

logger = logging.getLogger(__name__)

_client: Langfuse | None = None
_instrumented = False


def is_langfuse_configured() -> bool:
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key)


def init_observability() -> Langfuse | None:
    """初始化 Langfuse 客户端与 Pydantic AI OTel 追踪（未配置密钥时静默跳过）。"""
    global _client, _instrumented

    if not is_langfuse_configured():
        logger.info("未配置 Langfuse 密钥或已禁用，跳过可观测初始化")
        return None

    # 必须在首次 get_client() 前将配置写入环境变量
    os.environ["LANGFUSE_PUBLIC_KEY"] = settings.langfuse_public_key
    os.environ["LANGFUSE_SECRET_KEY"] = settings.langfuse_secret_key
    os.environ["LANGFUSE_BASE_URL"] = settings.langfuse_base_url

    try:
        client = get_client()
        if not _instrumented:
            Agent.instrument_all()
            _instrumented = True
        if client.auth_check():
            logger.info("Langfuse 可观测已启用 (%s)", settings.langfuse_base_url)
        else:
            logger.warning("Langfuse auth_check 未通过，请检查密钥与 LANGFUSE_BASE_URL")
        _client = client
        return client
    except Exception:
        logger.warning("Langfuse 初始化失败，将在无追踪模式下继续运行", exc_info=True)
        return None


def shutdown_observability() -> None:
    """应用退出时刷新并关闭 Langfuse OTel exporter。"""
    global _client
    if _client is None:
        return
    try:
        _client.shutdown()
    except Exception:
        logger.debug("Langfuse shutdown 异常", exc_info=True)
    finally:
        _client = None


class TraceRunHandle:
    """单次 Agent 对话轮次的追踪句柄，用于更新最终输出或状态。"""

    def __init__(self, span: Any | None = None) -> None:
        self._span = span

    def set_output(self, output: Any) -> None:
        if self._span is not None and output is not None:
            self._span.update(output=output)


@contextmanager
def trace_agent_turn(
    *,
    user_id: str,
    session_id: str,
    game_id: str,
    sandbox_id: str | None,
    user_input: str | None,
) -> Iterator[TraceRunHandle]:
    """为单轮对话建立 root agent observation，并透传 session_id/user_id/metadata/tags。"""
    if _client is None:
        yield TraceRunHandle()
        return

    metadata: dict[str, Any] = {"game_id": game_id}
    if sandbox_id:
        metadata["sandbox_id"] = sandbox_id

    with _client.start_as_current_observation(
        as_type="agent",
        name="game-chat",
        input=user_input,
        metadata=metadata,
    ) as span:
        with propagate_attributes(
            trace_name="game-chat",
            user_id=user_id,
            session_id=session_id,
            metadata=metadata,
            tags=["chat", "phaser4"],
        ):
            yield TraceRunHandle(span)
