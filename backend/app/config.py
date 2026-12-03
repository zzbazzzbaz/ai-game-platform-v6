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
    model: str = "deepseek:deepseek-flash"
    deepseek_api_key: str
    deepseek_base_url: str = "https://api.deepseek.com"

    # Platform DB
    database_url: str

    # Auth
    session_secret: str
    session_cookie: str = "aigame_v6_session"
    session_ttl_seconds: int = 2592000

    # Aliyun Agent Sandbox (Beijing)
    aliyun_region: str = "cn-beijing"
    fcsandbox_team_id: str = ""
    e2b_api_key: str
    e2b_api_url: str = "https://api.cn-beijing.sandbox.aliyuncs.com"
    e2b_domain: str = "cn-beijing.sandbox.aliyuncs.com"
    e2b_template: str
    sandbox_ttl_seconds: int = 300
    sandbox_platform_timeout_seconds: int = 600
    sandbox_sweep_interval_seconds: int = 15
    sandbox_workspace_dir: str = "/home/user/workspace"
    sandbox_game_port: int = 3000

    # Aliyun OSS (Beijing)
    oss_endpoint: str = "https://oss-cn-beijing.aliyuncs.com"
    oss_bucket: str
    oss_access_key_id: str
    oss_access_key_secret: str
    oss_prefix: str = "ai-game-platform-v6"

    # Game PostgreSQL (Hong Kong)
    pg_admin_host: str
    pg_admin_port: int = 10050
    pg_admin_user: str
    pg_admin_password: str
    pg_admin_db: str = "postgres"
    game_db_host: str
    game_db_port: int = 10050
    game_db_sslmode: str = "no-verify"
    game_db_password_master_secret: str

    # Tencent CloudBase CloudRun
    tencent_secret_id: str
    tencent_secret_key: str
    tcb_env_id: str
    tcb_region: str = "ap-shanghai"


settings = Settings()  # type: ignore[call-arg]
