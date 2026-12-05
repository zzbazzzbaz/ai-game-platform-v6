"""FC 3.0 Python SDK 最小可运行示例（alibabacloud_fc20230330）。

凭据只从环境变量读取，脚本中不含任何密钥：
  export ALIBABA_CLOUD_ACCESS_KEY_ID=...
  export ALIBABA_CLOUD_ACCESS_KEY_SECRET=...
  export FC_REGION=cn-beijing
  # 可选：使用独立 RAM 角色（不设置则走 FC 服务关联角色）
  export FC_ROLE_ARN=acs:ram::<account_id>:role/<role_name>
  export FC_OSS_BUCKET=ai-game-platform-v6-bj
  export FC_OSS_OBJECT=ai-game-platform-v6/research/fc3-runtime/research-app-v3.zip
  export FC_TEST_FUNCTION=research-sdk

依赖：
  uv venv --python 3.12
  uv pip install alibabacloud_fc20230330

说明：
  - 截至 2026-12，SDK 只有同步接口，没有官方 async client；FastAPI 中请用
    anyio.to_thread.run_sync / asyncio.to_thread 包装，避免阻塞事件循环。
  - endpoint 可以用 fcv3.<region>.aliyuncs.com（CLI 使用）或
    <account_id>.<region>.fc.aliyuncs.com（API 文档形式），两者实测都可用。
  - 删除顺序（实测）：触发器 -> 别名 -> 版本 -> 函数。
    DeleteFunction 对任一残留资源都会返回 409 FunctionNotEmpty。
"""

from __future__ import annotations

import json
import os
import time

from alibabacloud_fc20230330 import models
from alibabacloud_fc20230330.client import Client
from alibabacloud_tea_openapi import models as open_api_models
from Tea.exceptions import TeaException

REGION = os.environ.get("FC_REGION", "cn-beijing")
BUCKET = os.environ.get("FC_OSS_BUCKET", "ai-game-platform-v6-bj")
OBJECT = os.environ.get("FC_OSS_OBJECT", "ai-game-platform-v6/research/fc3-runtime/research-app-v3.zip")
NODE_LAYER = os.environ.get(
    "FC_NODE_LAYER", f"acs:fc:{REGION}:official:layers/Nodejs24/versions/2"
)


def make_client() -> Client:
    cfg = open_api_models.Config(
        access_key_id=os.environ["ALIBABA_CLOUD_ACCESS_KEY_ID"],
        access_key_secret=os.environ["ALIBABA_CLOUD_ACCESS_KEY_SECRET"],
        region_id=REGION,
    )
    cfg.endpoint = os.environ.get("FC_ENDPOINT", f"fcv3.{REGION}.aliyuncs.com")
    cfg.read_timeout = 60_000
    cfg.connect_timeout = 10_000
    return Client(cfg)


def create_game_function(client: Client, name: str) -> dict:
    """CreateFunction：custom.debian12 + Nodejs24 层 + OSS 代码 + HTTP 自定义端口。"""
    kwargs = dict(
        function_name=name,
        description="FC3 research example",
        runtime="custom.debian12",
        handler="index.handler",
        code=models.InputCodeLocation(oss_bucket_name=BUCKET, oss_object_name=OBJECT),
        cpu=0.5,
        memory_size=1024,
        disk_size=512,
        timeout=3600,
        instance_concurrency=100,
        internet_access=True,
        layers=[NODE_LAYER],
        custom_runtime_config=models.CustomRuntimeConfig(
            command=["/opt/nodejs24/bin/node"], args=["server/index.js"], port=3000
        ),
        environment_variables={
            "PATH": "/opt/nodejs24/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/sbin:/bin",
            "NODE_ENV": "production",
            "PORT": "3000",
        },
    )
    if os.environ.get("FC_ROLE_ARN"):
        kwargs["role"] = os.environ["FC_ROLE_ARN"]
    body = models.CreateFunctionInput(**kwargs)
    return client.create_function(models.CreateFunctionRequest(body=body)).body.to_map()


def update_code(client: Client, name: str, object_name: str) -> dict:
    """UpdateFunction：只传要改的字段（实测为增量更新，不会清空未传字段）。"""
    body = models.UpdateFunctionInput(
        code=models.InputCodeLocation(oss_bucket_name=BUCKET, oss_object_name=object_name),
        description=f"{name} updated at {int(time.time())}",
    )
    return client.update_function(name, models.UpdateFunctionRequest(body=body)).body.to_map()


def publish_and_alias(client: Client, name: str, version_desc: str = "release") -> str:
    """PublishFunctionVersion + CreateAlias/UpdateAlias。

    注意：代码/配置没有变化时 PublishFunctionVersion 会报 400
    VersionPublishError: No changes were made since last publish。
    """
    version = client.publish_function_version(
        name, models.PublishFunctionVersionRequest(body=models.PublishVersionInput(description=version_desc))
    ).body.to_map()["versionId"]
    try:
        client.get_alias(name, "live")
        client.update_alias(
            name,
            "live",
            models.UpdateAliasRequest(
                body=models.UpdateAliasInput(version_id=version, description="live")
            ),
        )
    except TeaException as exc:
        if exc.code != "AliasNotFound":
            raise
        client.create_alias(
            name,
            models.CreateAliasRequest(
                body=models.CreateAliasInput(alias_name="live", version_id=version, description="live")
            ),
        )
    return version


def create_http_trigger(client: Client, name: str, alias: str = "live") -> dict:
    """CreateTrigger：triggerConfig 是 JSON 字符串，不是对象；qualifier 必须指定版本/别名。"""
    trigger_config = json.dumps(
        {
            "authType": "anonymous",
            "methods": ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"],
        }
    )
    body = models.CreateTriggerInput(
        trigger_name="http",
        trigger_type="http",
        qualifier=alias,
        trigger_config=trigger_config,
        description="game http trigger",
    )
    return client.create_trigger(name, models.CreateTriggerRequest(body=body)).body.to_map()


def set_max_instances(client: Client, name: str, max_instances: int = 1) -> dict:
    """PutConcurrencyConfig：reservedConcurrency 的实测语义是“该函数/版本可用的实例数上限”。

    它不是请求并发数上限。要让一个游戏固定 1 个实例、同时允许 100 个并发连接：
      reservedConcurrency = 1
      instanceConcurrency = 100（CreateFunction/UpdateFunction）
    """
    return client.put_concurrency_config(
        name,
        models.PutConcurrencyConfigRequest(
            body=models.PutConcurrencyInput(reserved_concurrency=max_instances)
        ),
    ).body.to_map()


def delete_function_cascade(client: Client, name: str) -> None:
    """删除顺序（实测）：触发器 -> 别名 -> 版本 -> 函数。

    - DeleteFunction 对残留触发器/别名/版本都会 409 FunctionNotEmpty。
    - DeleteFunctionVersion 被别名引用会 409 VersionAlreadyInUse。
    """
    triggers = client.list_triggers(name, models.ListTriggersRequest()).body.to_map().get("triggers", [])
    for trigger in triggers:
        client.delete_trigger(name, trigger["triggerName"])

    aliases = client.list_aliases(name, models.ListAliasesRequest()).body.to_map().get("aliases", [])
    for alias in aliases:
        client.delete_alias(name, alias["aliasName"])

    versions = (
        client.list_function_versions(name, models.ListFunctionVersionsRequest())
        .body.to_map()
        .get("versions", [])
    )
    for version in versions:
        client.delete_function_version(name, str(version["versionId"]))

    try:
        client.delete_concurrency_config(name)
    except TeaException:
        pass
    client.delete_function(name)


def main() -> None:
    client = make_client()
    name = os.environ.get("FC_TEST_FUNCTION", "research-sdk")

    try:
        client.get_function(name, models.GetFunctionRequest())
        print("exists, cleaning first:", name)
        delete_function_cascade(client, name)
    except TeaException as exc:
        if exc.code != "FunctionNotFound":
            raise

    print("CreateFunction:", create_game_function(client, name)["functionId"])
    print("UpdateFunction:", update_code(client, name, OBJECT)["lastModifiedTime"])
    version = publish_and_alias(client, name)
    print("published version:", version)
    trigger = create_http_trigger(client, name)
    print("trigger url:", trigger["httpTrigger"]["urlInternet"])
    print("GetTrigger:", client.get_trigger(name, "http").body.to_map()["qualifier"])
    print("PutConcurrencyConfig:", set_max_instances(client, name, 1))
    print("GetConcurrencyConfig:", client.get_concurrency_config(name).body.to_map())

    # 常用错误码：
    #   FunctionNotFound 404 / FunctionAlreadyExists 409
    #   ConcurrentUpdateError 409（并发更新同一函数，指数退避重试）
    #   FunctionNotEmpty 409（还有触发器/别名/版本）
    #   VersionAlreadyInUse 409（版本被别名引用）
    try:
        client.get_function("research-does-not-exist", models.GetFunctionRequest())
    except TeaException as exc:
        print("expected error:", exc.code, exc.status_code)

    delete_function_cascade(client, name)
    print("deleted:", name)


if __name__ == "__main__":
    main()
