from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import uuid

import psycopg
from psycopg import sql

from app.config import settings
from app.constants import (
    GAME_PG_CONNECT_TIMEOUT_SECONDS,
    GAME_PG_DB_PREFIX,
    GAME_PG_ROLE_SUFFIX,
)


def game_sid(game_id: uuid.UUID | str) -> str:
    return str(game_id).replace("-", "")


class GamePgClient:
    """北京独立游戏业务 PostgreSQL 管理员驱动（按游戏隔离建库与授权）。"""

    def _derive_password(self, game_id: uuid.UUID) -> str:
        digest = hmac.new(
            settings.game_db_password_master_secret.encode("utf-8"),
            str(game_id).encode("utf-8"),
            hashlib.sha256,
        ).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("utf-8")

    def build_url(self, game_id: uuid.UUID) -> str:
        sid = game_sid(game_id)
        dbname = f"{GAME_PG_DB_PREFIX}{sid}"
        role = f"{GAME_PG_DB_PREFIX}{sid}{GAME_PG_ROLE_SUFFIX}"
        password = self._derive_password(game_id)
        return (
            f"postgresql://{role}:{password}"
            f"@{settings.game_db_host}:{settings.game_db_port}/{dbname}"
            f"?sslmode={settings.game_db_sslmode}"
        )

    def _provision_sync(self, game_id: uuid.UUID) -> str:
        sid = game_sid(game_id)
        dbname = f"{GAME_PG_DB_PREFIX}{sid}"
        role = f"{GAME_PG_DB_PREFIX}{sid}{GAME_PG_ROLE_SUFFIX}"
        password = self._derive_password(game_id)

        with psycopg.connect(
            host=settings.pg_admin_host,
            port=settings.pg_admin_port,
            dbname=settings.pg_admin_db,
            user=settings.pg_admin_user,
            password=settings.pg_admin_password,
            sslmode=settings.game_db_sslmode,
            connect_timeout=GAME_PG_CONNECT_TIMEOUT_SECONDS,
            autocommit=True,
        ) as admin_conn:
            with admin_conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
                if cur.fetchone() is None:
                    cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))

                cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
                if cur.fetchone() is None:
                    cur.execute(
                        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(password)
                        )
                    )
                else:
                    cur.execute(
                        sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                            sql.Identifier(role), sql.Literal(password)
                        )
                    )

                cur.execute(
                    sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(
                        sql.Identifier(dbname)
                    )
                )
                cur.execute(
                    sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                        sql.Identifier(dbname), sql.Identifier(role)
                    )
                )

        with psycopg.connect(
            host=settings.pg_admin_host,
            port=settings.pg_admin_port,
            dbname=dbname,
            user=settings.pg_admin_user,
            password=settings.pg_admin_password,
            sslmode=settings.game_db_sslmode,
            connect_timeout=GAME_PG_CONNECT_TIMEOUT_SECONDS,
            autocommit=True,
        ) as game_conn:
            with game_conn.cursor() as cur:
                cur.execute(
                    sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                        sql.Identifier(role)
                    )
                )

        return self.build_url(game_id)

    async def provision_database(self, game_id: uuid.UUID) -> str:
        return await asyncio.to_thread(self._provision_sync, game_id)
