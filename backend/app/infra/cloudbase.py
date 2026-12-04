from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any

import httpx
from tencentcloud.common import credential
from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.tcb.v20180608 import models as tcb_models
from tencentcloud.tcb.v20180608 import tcb_client
from tencentcloud.tcbr.v20220217 import models as tcbr_models
from tencentcloud.tcbr.v20220217 import tcbr_client

from app.config import settings
from app.exceptions import CloudBaseError
from app.utils.ids import game_sid

logger = logging.getLogger(__name__)

TCB_API_ENDPOINT = "tcb.tencentcloudapi.com"
TCBR_API_ENDPOINT = "tcbr.tencentcloudapi.com"
CLOUDBASE_SERVER_PREFIX = "g-"
CLOUDBASE_CONTAINER_PORT = 3000
CLOUDBASE_UPLOAD_TIMEOUT_SECONDS = 300.0
CLOUDBASE_SUBMIT_MAX_ATTEMPTS = 12
CLOUDBASE_SUBMIT_RETRY_INTERVAL_SECONDS = 20
CLOUDBASE_POLL_TIMEOUT_SECONDS = 900
CLOUDBASE_POLL_INTERVAL_SECONDS = 10
CLOUDBASE_FAILED_RECORD_STATUSES = frozenset({"fail", "failed", "error", "build_fail"})
CLOUDBASE_ONLINE_SERVER_STATUSES = frozenset({"", "running", "normal", "online"})
CLOUDBASE_READY_RECORD_STATUS = "normal"
CLOUDBASE_HEALTH_CHECK_PATH = "/api/health"
CLOUDBASE_HEALTH_CHECK_TIMEOUT_SECONDS = 20.0
CLOUDBASE_HEALTH_CHECK_MAX_ATTEMPTS = 40
CLOUDBASE_HEALTH_CHECK_INTERVAL_SECONDS = 5


class CloudBaseClient:
    """腾讯云 CloudBase 云托管（容器型）发布客户端。"""

    def __init__(self) -> None:
        cred = credential.Credential(settings.tencent_secret_id, settings.tencent_secret_key)

        tcb_http = HttpProfile(endpoint=TCB_API_ENDPOINT)
        self._tcb = tcb_client.TcbClient(cred, settings.tcb_region, ClientProfile(httpProfile=tcb_http))

        tcbr_http = HttpProfile(endpoint=TCBR_API_ENDPOINT)
        self._tcbr = tcbr_client.TcbrClient(cred, settings.tcb_region, ClientProfile(httpProfile=tcbr_http))

    @staticmethod
    def server_name(game_id: uuid.UUID) -> str:
        return f"{CLOUDBASE_SERVER_PREFIX}{game_sid(game_id)}"

    @staticmethod
    def _server_req[ReqT](req_cls: type[ReqT], server_name: str) -> ReqT:
        req: Any = req_cls()
        req.EnvId = settings.tcb_env_id
        req.ServerName = server_name
        return req

    def _latest_deploy_record(self, server_name: str) -> tcbr_models.DeployRecord | None:
        req = self._server_req(tcbr_models.DescribeCloudRunDeployRecordRequest, server_name)
        resp = self._tcbr.DescribeCloudRunDeployRecord(req)
        records = resp.DeployRecords or []
        if not records:
            return None
        return max(records, key=lambda r: r.DeployTime or "")

    def _latest_deploy_time(self, server_name: str) -> str | None:
        try:
            latest = self._latest_deploy_record(server_name)
            return latest.DeployTime if latest is not None else None
        except TencentCloudSDKException:
            return None

    def _server_exists(self, server_name: str) -> bool:
        try:
            req = self._server_req(tcbr_models.DescribeCloudRunServerDetailRequest, server_name)
            self._tcbr.DescribeCloudRunServerDetail(req)
            return True
        except TencentCloudSDKException:
            return False

    def _submit_deploy_sync(
        self, server_name: str, zip_bytes: bytes, env_vars: dict[str, str]
    ) -> str | None:
        prev_time = self._latest_deploy_time(server_name)

        build_req = tcb_models.DescribeCloudBaseBuildServiceRequest()
        build_req.EnvId = settings.tcb_env_id
        build_req.ServiceName = server_name
        build_resp = self._tcb.DescribeCloudBaseBuildService(build_req)

        headers = {kv.Key: kv.Value for kv in (build_resp.UploadHeaders or [])}
        with httpx.Client(timeout=CLOUDBASE_UPLOAD_TIMEOUT_SECONDS) as client:
            put_res = client.put(build_resp.UploadUrl, content=zip_bytes, headers=headers)
            put_res.raise_for_status()

        def _item(
            key: str,
            *,
            val: str | None = None,
            int_val: int | None = None,
            bool_val: bool | None = None,
            arr_val: list[str] | None = None,
        ) -> tcbr_models.DiffConfigItem:
            item = tcbr_models.DiffConfigItem()
            item.Key = key
            if val is not None:
                item.Value = val
            if int_val is not None:
                item.IntValue = int_val
            if bool_val is not None:
                item.BoolValue = bool_val
            if arr_val is not None:
                item.ArrayValue = arr_val
            return item

        items = [
            _item("AccessTypes", arr_val=["PUBLIC"]),
            _item("MinNum", int_val=0),
            _item("EnvParam", val=json.dumps(env_vars)),
            _item("InitialDelaySeconds", int_val=0),
            _item("HasDockerfile", bool_val=True),
            _item("Port", int_val=CLOUDBASE_CONTAINER_PORT),
            _item("Dockerfile", val="Dockerfile"),
        ]

        deploy_info = tcbr_models.DeployParam()
        deploy_info.DeployType = "package"
        deploy_info.PackageName = build_resp.PackageName
        deploy_info.PackageVersion = build_resp.PackageVersion
        deploy_info.ReleaseType = "FULL"

        exists = self._server_exists(server_name)
        for attempt in range(CLOUDBASE_SUBMIT_MAX_ATTEMPTS):
            try:
                req_cls, action = (
                    (tcbr_models.UpdateCloudRunServerRequest, self._tcbr.UpdateCloudRunServer)
                    if exists
                    else (tcbr_models.CreateCloudRunServerRequest, self._tcbr.CreateCloudRunServer)
                )
                req: Any = self._server_req(req_cls, server_name)
                req.DeployInfo = deploy_info
                req.Items = items
                action(req)
                return prev_time
            except TencentCloudSDKException as err:
                msg = str(err)
                if (
                    ("ResourceInUse" in msg or "运行中" in msg)
                    and attempt < CLOUDBASE_SUBMIT_MAX_ATTEMPTS - 1
                ):
                    time.sleep(CLOUDBASE_SUBMIT_RETRY_INTERVAL_SECONDS)
                    exists = self._server_exists(server_name)
                    continue
                raise CloudBaseError(f"提交云托管部署失败: {err}") from err
        raise CloudBaseError("云托管服务持续繁忙，提交超时")

    def _poll_ready_sync(self, server_name: str, prev_deploy_time: str | None) -> str:
        deadline = time.monotonic() + CLOUDBASE_POLL_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                detail_req = self._server_req(
                    tcbr_models.DescribeCloudRunServerDetailRequest, server_name
                )
                detail = self._tcbr.DescribeCloudRunServerDetail(detail_req)
                base_info = detail.BaseInfo
                domain = (base_info.DefaultDomainName or "").strip() if base_info else ""
                status = (base_info.Status or "").lower() if base_info else ""

                latest = self._latest_deploy_record(server_name)
                if latest is not None:
                    rec_status = (latest.Status or "").lower()
                    if (
                        latest.DeployTime != prev_deploy_time
                        and rec_status in CLOUDBASE_FAILED_RECORD_STATUSES
                    ):
                        raise CloudBaseError(f"CloudBase 镜像构建或发布失败（状态: {latest.Status}）")
                    if (
                        domain
                        and status in CLOUDBASE_ONLINE_SERVER_STATUSES
                        and latest.DeployTime != prev_deploy_time
                        and rec_status == CLOUDBASE_READY_RECORD_STATUS
                    ):
                        url = domain if domain.startswith("http") else f"https://{domain}"
                        return url.rstrip("/")
            except CloudBaseError:
                raise
            except Exception as err:
                logger.debug("轮询 CloudRun 状态暂未就绪: %s", err)
            time.sleep(CLOUDBASE_POLL_INTERVAL_SECONDS)
        raise CloudBaseError("等待 CloudBase 云托管服务就绪超时（15 分钟）")

    async def deploy_package(self, game_id: uuid.UUID, zip_bytes: bytes) -> str:
        server_name = self.server_name(game_id)
        env_vars = {"PORT": str(CLOUDBASE_CONTAINER_PORT), "NODE_ENV": "production"}

        prev_time = await asyncio.to_thread(self._submit_deploy_sync, server_name, zip_bytes, env_vars)
        base_url = await asyncio.to_thread(self._poll_ready_sync, server_name, prev_time)

        last_error = "无响应"
        async with httpx.AsyncClient(
            timeout=CLOUDBASE_HEALTH_CHECK_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            for _ in range(CLOUDBASE_HEALTH_CHECK_MAX_ATTEMPTS):
                try:
                    resp = await client.get(f"{base_url}{CLOUDBASE_HEALTH_CHECK_PATH}")
                    if resp.status_code == 200:
                        return base_url
                    last_error = f"HTTP {resp.status_code}"
                except Exception as err:
                    last_error = str(err)
                await asyncio.sleep(CLOUDBASE_HEALTH_CHECK_INTERVAL_SECONDS)

        raise CloudBaseError(
            f"CloudBase 服务健康检查未通过 ({base_url}{CLOUDBASE_HEALTH_CHECK_PATH}): {last_error}"
        )
