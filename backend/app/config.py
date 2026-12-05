from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV) if ROOT_ENV.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM
    model: str
    deepseek_api_key: str
    deepseek_base_url: str

    # Platform DB
    database_url: str

    # Auth
    session_secret: str
    session_cookie: str
    session_ttl_seconds: int

    # Sandbox
    aliyun_region: str
    fcsandbox_team_id: str
    e2b_api_key: str
    e2b_api_url: str
    e2b_domain: str
    e2b_template: str
    sandbox_ttl_seconds: int
    sandbox_platform_timeout_seconds: int
    sandbox_sweep_interval_seconds: int
    sandbox_workspace_dir: str
    sandbox_game_port: int

    # OSS
    oss_endpoint: str
    oss_bucket: str
    oss_access_key_id: str
    oss_access_key_secret: str
    oss_prefix: str

    # Game DB
    pg_admin_user: str
    pg_admin_password: str
    pg_admin_db: str
    game_db_host: str
    game_db_port: int
    game_db_sslmode: str

    # FC 3.0 游戏运行时
    fc_region: str = "cn-beijing"
    fc_endpoint: str = "fcv3.cn-beijing.aliyuncs.com"
    fc_access_key_id: str = ""
    fc_access_key_secret: str = ""
    fc_role_arn: str = ""
    fc_function_prefix: str = "g-"
    fc_runtime: str = "custom.debian12"
    fc_node_layer: str = "acs:fc:cn-beijing:official:layers/Nodejs24/versions/2"
    fc_node_bin: str = "/opt/nodejs24/bin/node"
    fc_cpu: float = 0.5
    fc_memory_mb: int = 1024
    fc_disk_mb: int = 512
    fc_instance_concurrency: int = 100
    fc_max_instances: int = 1
    fc_timeout_seconds: int = 3600
    fc_api_concurrency: int = 5
    fc_healthcheck_timeout_seconds: int = 60
    play_domain: str = "play.chatgqt.top"
    play_proxy_token: str = ""

    # Observability (Langfuse)
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_base_url: str


settings = Settings()  # type: ignore[call-arg]
