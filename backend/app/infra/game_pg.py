from __future__ import annotations

import asyncio
import secrets
import uuid
from typing import Any

import psycopg
from psycopg import sql

from app.config import settings
from app.utils.ids import game_sid

GAME_PG_DB_PREFIX = "game_"
GAME_PG_ROLE_SUFFIX = "_rw"
GAME_PG_PASSWORD_BYTES = 24
GAME_PG_CONNECT_TIMEOUT_SECONDS = 15


class GamePgClient:
    """游戏业务 PostgreSQL 管理员驱动（按游戏隔离建库与授权）。"""

    @staticmethod
    def _generate_password() -> str:
        return secrets.token_urlsafe(GAME_PG_PASSWORD_BYTES)

    @staticmethod
    def _identifiers(game_id: uuid.UUID) -> tuple[str, str]:
        sid = game_sid(game_id)
        dbname = f"{GAME_PG_DB_PREFIX}{sid}"
        role = f"{GAME_PG_DB_PREFIX}{sid}{GAME_PG_ROLE_SUFFIX}"
        return dbname, role

    @staticmethod
    def _connect_admin(dbname: str) -> psycopg.Connection[Any]:
        return psycopg.connect(
            host=settings.game_db_host,
            port=settings.game_db_port,
            dbname=dbname,
            user=settings.pg_admin_user,
            password=settings.pg_admin_password,
            sslmode=settings.game_db_sslmode,
            connect_timeout=GAME_PG_CONNECT_TIMEOUT_SECONDS,
            autocommit=True,
        )

    def build_url(self, game_id: uuid.UUID, password: str) -> str:
        dbname, role = self._identifiers(game_id)
        return (
            f"postgresql://{role}:{password}"
            f"@{settings.game_db_host}:{settings.game_db_port}/{dbname}"
            f"?sslmode={settings.game_db_sslmode}"
        )

    def _provision_sync(self, game_id: uuid.UUID) -> str:
        dbname, role = self._identifiers(game_id)
        password = self._generate_password()

        with self._connect_admin(settings.pg_admin_db) as admin_conn:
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

        with self._connect_admin(dbname) as game_conn:
            with game_conn.cursor() as cur:
                cur.execute(
                    sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                        sql.Identifier(role)
                    )
                )

        return self.build_url(game_id, password)

    async def provision_database(self, game_id: uuid.UUID) -> str:
        return await asyncio.to_thread(self._provision_sync, game_id)
