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
    pg_admin_host: str
    pg_admin_port: int
    pg_admin_user: str
    pg_admin_password: str
    pg_admin_db: str
    game_db_host: str
    game_db_port: int
    game_db_sslmode: str
    game_db_password_master_secret: str

    # CloudBase
    tencent_secret_id: str
    tencent_secret_key: str
    tcb_env_id: str
    tcb_region: str

    # Observability (Langfuse)
    langfuse_public_key: str
    langfuse_secret_key: str
    langfuse_base_url: str


settings = Settings()  # type: ignore[call-arg]
