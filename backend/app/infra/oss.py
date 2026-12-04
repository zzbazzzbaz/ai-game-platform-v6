from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import oss2

from app.config import settings
from app.constants import (
    OSS_DELETE_BATCH_SIZE,
    OSS_PRESIGN_EXPIRES_SECONDS,
    OSS_SNAPSHOT_TS_FORMAT,
)


class OssClient:
    """阿里云北京 OSS 客户端封装（负责工作区快照与部署归档包存取）。"""

    def __init__(self) -> None:
        auth = oss2.Auth(settings.oss_access_key_id, settings.oss_access_key_secret)
        self._bucket = oss2.Bucket(auth, settings.oss_endpoint, settings.oss_bucket)
        self._prefix = settings.oss_prefix.strip("/")

    def game_prefix(self, game_id: uuid.UUID) -> str:
        return f"{self._prefix}/games/{game_id}/"

    def workspace_snapshot_key(self, game_id: uuid.UUID) -> str:
        ts = datetime.now(UTC).strftime(OSS_SNAPSHOT_TS_FORMAT)
        return f"{self._prefix}/games/{game_id}/workspace/{ts}.tar.gz"

    def deployment_archive_key(self, game_id: uuid.UUID, seq: int) -> str:
        return f"{self._prefix}/games/{game_id}/deployments/v{seq}.zip"

    async def presign_put(self, key: str, expires: int = OSS_PRESIGN_EXPIRES_SECONDS) -> str:
        return await asyncio.to_thread(
            self._bucket.sign_url, "PUT", key, expires, slash_safe=True
        )

    async def presign_get(self, key: str, expires: int = OSS_PRESIGN_EXPIRES_SECONDS) -> str:
        return await asyncio.to_thread(
            self._bucket.sign_url, "GET", key, expires, slash_safe=True
        )

    async def put_bytes(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(self._bucket.put_object, key, data)

    async def exists(self, key: str) -> bool:
        def _check() -> bool:
            try:
                meta = self._bucket.head_object(key)
                return (meta.content_length or 0) > 0
            except oss2.exceptions.NotFound:
                return False

        return await asyncio.to_thread(_check)

    async def delete_prefix(self, prefix: str) -> None:
        def _delete() -> None:
            batch: list[str] = []
            for obj in oss2.ObjectIterator(self._bucket, prefix=prefix):
                batch.append(obj.key)
                if len(batch) >= OSS_DELETE_BATCH_SIZE:
                    self._bucket.batch_delete_objects(batch)
                    batch.clear()
            if batch:
                self._bucket.batch_delete_objects(batch)

        await asyncio.to_thread(_delete)
