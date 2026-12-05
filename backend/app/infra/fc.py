from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlparse

from alibabacloud_fc20230330 import models
from alibabacloud_fc20230330.client import Client
from alibabacloud_tea_openapi import models as open_api_models
from Tea.exceptions import TeaException

from app.config import settings
from app.exceptions import RuntimeDeployError
from app.utils.ids import game_sid

logger = logging.getLogger(__name__)

T = TypeVar("T")

FC_CONTAINER_PORT = 3000
FC_DEFAULT_HANDLER = "index.handler"
FC_RETRY_DELAYS_SECONDS = (0.2, 0.5, 1.0, 2.0, 4.0)
FC_TRIGGER_HTTP_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]
FC_SDK_READ_TIMEOUT_MS = 60_000
FC_SDK_CONNECT_TIMEOUT_MS = 10_000


@dataclass(frozen=True)
class FcPublishedVersion:
    function_name: str
    version_id: str
    url: str
    runtime_host: str


def _tea_status_code(err: TeaException) -> int | None:
    for attr in ("status_code", "statusCode"):
        val = getattr(err, attr, None)
        if isinstance(val, int):
            return val
    if isinstance(err.data, dict) and isinstance(err.data.get("statusCode"), int):
        return err.data["statusCode"]
    return None


def _is_not_found(err: TeaException) -> bool:
    return err.code == "FunctionNotFound" or _tea_status_code(err) == 404


def _is_already_exists(err: TeaException) -> bool:
    code = err.code or ""
    return "AlreadyExists" in code or _tea_status_code(err) == 409


def _is_retryable(err: TeaException) -> bool:
    if err.code == "ConcurrentUpdateError":
        return True
    status = _tea_status_code(err)
    return status in {429, 500, 502, 503, 504}


class FcClient:
    def __init__(self) -> None:
        cfg = open_api_models.Config(
            access_key_id=settings.fc_access_key_id,
            access_key_secret=settings.fc_access_key_secret,
            region_id=settings.fc_region,
        )
        cfg.endpoint = settings.fc_endpoint
        cfg.read_timeout = FC_SDK_READ_TIMEOUT_MS
        cfg.connect_timeout = FC_SDK_CONNECT_TIMEOUT_MS
        self._client = Client(cfg)
        self._sem = asyncio.Semaphore(settings.fc_api_concurrency)

    @staticmethod
    def function_name(game_id: uuid.UUID) -> str:
        return f"{settings.fc_function_prefix}{game_sid(game_id)}"

    @staticmethod
    def build_environment_variables() -> dict[str, str]:
        node_bin_dir = str(Path(settings.fc_node_bin).parent)
        env_vars = {
            "PATH": f"{node_bin_dir}:/usr/local/bin:/usr/local/sbin:/usr/bin:/sbin:/bin",
            "NODE_ENV": "production",
            "PORT": str(FC_CONTAINER_PORT),
        }
        if settings.play_proxy_token:
            env_vars["PLAY_PROXY_TOKEN"] = settings.play_proxy_token
        return env_vars

    async def _call_fc(self, op_name: str, fn: Callable[[], T]) -> T:
        for attempt in range(len(FC_RETRY_DELAYS_SECONDS) + 1):
            try:
                async with self._sem:
                    return await asyncio.to_thread(fn)
            except TeaException as err:
                if _is_retryable(err) and attempt < len(FC_RETRY_DELAYS_SECONDS):
                    delay = FC_RETRY_DELAYS_SECONDS[attempt]
                    logger.warning("FC %s 可重试异常 (%s), %.1fs 后重试", op_name, err.code, delay)
                    await asyncio.sleep(delay)
                    continue
                raise
            except Exception as err:
                raise RuntimeDeployError(f"FC {op_name} 调用异常: {err}") from err
        raise RuntimeDeployError(f"FC {op_name} 重试耗尽")

    @staticmethod
    def _extract_version_id(resp: Any) -> str:
        body = getattr(resp, "body", None)
        version = getattr(body, "version_id", None)
        if not version and hasattr(body, "to_map"):
            version = body.to_map().get("versionId")
        version_id = str(version or "").strip()
        if not version_id:
            raise RuntimeDeployError("FC 发布版本未返回 versionId")
        return version_id

    @staticmethod
    def _extract_trigger_url(resp: Any) -> tuple[str, str]:
        body = getattr(resp, "body", None)
        trig_map = body.to_map() if hasattr(body, "to_map") else {}
        http_trigger = trig_map.get("httpTrigger") or {}
        raw_url = http_trigger.get("urlInternet")
        if not raw_url:
            http_obj = getattr(body, "http_trigger", None)
            raw_url = getattr(http_obj, "url_internet", None)
        url = str(raw_url or "").strip().rstrip("/")
        runtime_host = urlparse(url).netloc if url else ""
        if not url or not runtime_host:
            raise RuntimeDeployError(f"FC HTTP 触发器未返回有效公网地址: {trig_map}")
        return url, runtime_host

    def _build_runtime_fields(self, game_id: uuid.UUID, oss_key: str) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "description": f"AI Game {game_id} oss={oss_key}",
            "runtime": settings.fc_runtime,
            "handler": FC_DEFAULT_HANDLER,
            "code": models.InputCodeLocation(
                oss_bucket_name=settings.oss_bucket,
                oss_object_name=oss_key,
            ),
            "cpu": settings.fc_cpu,
            "memory_size": settings.fc_memory_mb,
            "disk_size": settings.fc_disk_mb,
            "timeout": settings.fc_timeout_seconds,
            "instance_concurrency": settings.fc_instance_concurrency,
            "internet_access": True,
            "layers": [settings.fc_node_layer],
            "custom_runtime_config": models.CustomRuntimeConfig(
                command=[settings.fc_node_bin],
                args=["server/index.js"],
                port=FC_CONTAINER_PORT,
            ),
            "environment_variables": self.build_environment_variables(),
        }
        if settings.fc_role_arn.strip():
            fields["role"] = settings.fc_role_arn.strip()
        return fields

    async def publish_version(self, game_id: uuid.UUID, oss_key: str) -> FcPublishedVersion:
        func_name = self.function_name(game_id)
        fields = self._build_runtime_fields(game_id, oss_key)

        try:
            exists = True
            try:
                await self._call_fc(
                    "GetFunction",
                    lambda: self._client.get_function(func_name, models.GetFunctionRequest()),
                )
            except TeaException as err:
                if not _is_not_found(err):
                    raise
                exists = False

            if not exists:
                create_body = models.CreateFunctionInput(function_name=func_name, **fields)
                await self._call_fc(
                    "CreateFunction",
                    lambda: self._client.create_function(
                        models.CreateFunctionRequest(body=create_body)
                    ),
                )
            else:
                update_body = models.UpdateFunctionInput(**fields)
                await self._call_fc(
                    "UpdateFunction",
                    lambda: self._client.update_function(
                        func_name, models.UpdateFunctionRequest(body=update_body)
                    ),
                )

            conc_body = models.PutConcurrencyInput(
                reserved_concurrency=settings.fc_max_instances
            )
            await self._call_fc(
                "PutConcurrencyConfig",
                lambda: self._client.put_concurrency_config(
                    func_name, models.PutConcurrencyConfigRequest(body=conc_body)
                ),
            )

            pub_req = models.PublishFunctionVersionRequest(
                body=models.PublishVersionInput(description=f"oss={oss_key}")
            )
            pub_resp = await self._call_fc(
                "PublishFunctionVersion",
                lambda: self._client.publish_function_version(func_name, pub_req),
            )
            version_id = self._extract_version_id(pub_resp)

            trigger_name = f"v-{version_id}"
            trigger_config = json.dumps(
                {"authType": "anonymous", "methods": FC_TRIGGER_HTTP_METHODS}
            )
            trig_input = models.CreateTriggerInput(
                trigger_name=trigger_name,
                trigger_type="http",
                qualifier=version_id,
                trigger_config=trigger_config,
                description=f"game version {version_id}",
            )
            try:
                trig_resp = await self._call_fc(
                    "CreateTrigger",
                    lambda: self._client.create_trigger(
                        func_name, models.CreateTriggerRequest(body=trig_input)
                    ),
                )
            except TeaException as err:
                if not _is_already_exists(err):
                    raise
                trig_resp = await self._call_fc(
                    "GetTrigger",
                    lambda: self._client.get_trigger(func_name, trigger_name),
                )

            url, runtime_host = self._extract_trigger_url(trig_resp)
            return FcPublishedVersion(
                function_name=func_name,
                version_id=version_id,
                url=url,
                runtime_host=runtime_host,
            )
        except RuntimeDeployError:
            raise
        except TeaException as err:
            raise RuntimeDeployError(f"FC 发布版本失败 ({func_name}): {err.message or err.code or err}") from err
