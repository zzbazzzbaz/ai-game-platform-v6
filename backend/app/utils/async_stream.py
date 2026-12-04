from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable


class _Sentinel:
    pass


_STREAM_END = _Sentinel()


def run_detached_stream[T](
    runner: Callable[[Callable[[T], Awaitable[None]]], Awaitable[None]],
    *,
    task_set: set[asyncio.Task[None]],
) -> AsyncIterator[T]:
    """在后台独立 Task 中运行流生产者；客户端断开消费后不中断生产者执行。"""
    queue: asyncio.Queue[T | _Sentinel] = asyncio.Queue()
    client_connected = True

    async def emit(item: T) -> None:
        if client_connected:
            await queue.put(item)

    async def _drive() -> None:
        try:
            await runner(emit)
        finally:
            await queue.put(_STREAM_END)

    task = asyncio.create_task(_drive())
    task_set.add(task)
    task.add_done_callback(task_set.discard)

    async def _consume() -> AsyncIterator[T]:
        nonlocal client_connected
        try:
            while True:
                item = await queue.get()
                if isinstance(item, _Sentinel):
                    break
                yield item
        finally:
            client_connected = False

    return _consume()
