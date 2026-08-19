import json
import os
import uuid
from typing import Any, Dict, List, Optional

import asyncpg


class DatabaseError(Exception):
    """Base exception for database-related errors."""


class DatabaseNotConfiguredError(DatabaseError):
    """Raised when DATABASE_URL is not configured."""


class DatabaseOperationError(DatabaseError):
    """Raised when a database operation fails."""


class Database:
    def __init__(self, database_url: Optional[str] = None) -> None:
        self.database_url = database_url or os.getenv("DATABASE_URL")
        self.pool: Optional[asyncpg.pool.Pool] = None

    async def connect(self) -> None:
        if not self.database_url:
            raise DatabaseNotConfiguredError(
                "DATABASE_URL is not set. Add it to your environment before starting the backend."
            )

        try:
            self.pool = await asyncpg.create_pool(
                dsn=self.database_url,
                min_size=1,
                max_size=5,
            )
        except Exception as exc:
            raise DatabaseOperationError(
                "Failed to connect to the PostgreSQL database."
            ) from exc

    async def disconnect(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    async def init_schema(self) -> None:
        pool = self._require_pool()

        statements = [
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS aws_accounts (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                account_id TEXT NOT NULL,
                account_name TEXT NOT NULL,
                role_arn TEXT NOT NULL,
                external_id TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE (user_id, account_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                aws_account_id TEXT,
                region TEXT,
                resource_group TEXT,
                resources_scanned INTEGER NOT NULL DEFAULT 0,
                issues_found INTEGER NOT NULL DEFAULT 0,
                estimated_savings TEXT,
                analysis_result JSONB,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            ALTER TABLE analyses
            ADD COLUMN IF NOT EXISTS aws_account_id TEXT
            """,
            """
            ALTER TABLE analyses
            ADD COLUMN IF NOT EXISTS region TEXT
            """,
            """
            ALTER TABLE analyses
            ADD COLUMN IF NOT EXISTS resource_group TEXT
            """,
            """
            ALTER TABLE analyses
            ALTER COLUMN resource_group DROP NOT NULL
            """,
            """
            CREATE INDEX IF NOT EXISTS analyses_user_id_created_at_idx
            ON analyses (user_id, created_at DESC)
            """,
            """
            CREATE INDEX IF NOT EXISTS aws_accounts_user_id_account_id_idx
            ON aws_accounts (user_id, account_id)
            """,
        ]

        try:
            async with pool.acquire() as connection:
                async with connection.transaction():
                    for statement in statements:
                        await connection.execute(statement)
        except Exception as exc:
            raise DatabaseOperationError(
                "Failed to initialize the PostgreSQL schema."
            ) from exc

    async def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    SELECT id, email, password_hash, created_at
                    FROM users
                    WHERE email = $1
                    """,
                    email.strip().lower(),
                )
                if record is None:
                    return None
                return self._serialize_user(record)
        except Exception as exc:
            raise DatabaseOperationError("Failed to load the user record.") from exc

    async def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    SELECT id, email, password_hash, created_at
                    FROM users
                    WHERE id = $1
                    """,
                    user_id,
                )
                if record is None:
                    return None
                return self._serialize_user(record)
        except Exception as exc:
            raise DatabaseOperationError("Failed to load the user record.") from exc

    async def create_user(self, email: str, password_hash: str) -> Dict[str, Any]:
        pool = self._require_pool()
        user_id = str(uuid.uuid4())

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    INSERT INTO users (id, email, password_hash)
                    VALUES ($1, $2, $3)
                    RETURNING id, email, password_hash, created_at
                    """,
                    user_id,
                    email.strip().lower(),
                    password_hash,
                )
                return self._serialize_user(record)
        except Exception as exc:
            raise DatabaseOperationError("Failed to create the user record.") from exc

    async def set_user_password(self, user_id: str, password_hash: str) -> Dict[str, Any]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    UPDATE users
                    SET password_hash = $2
                    WHERE id = $1
                    RETURNING id, email, password_hash, created_at
                    """,
                    user_id,
                    password_hash,
                )
                if record is None:
                    raise DatabaseOperationError("User not found while setting password.")
                return self._serialize_user(record)
        except Exception as exc:
            if isinstance(exc, DatabaseOperationError):
                raise exc
            raise DatabaseOperationError("Failed to update the user password.") from exc

    async def upsert_aws_account(
        self,
        *,
        user_id: str,
        account_id: str,
        account_name: str,
        role_arn: str,
        external_id: Optional[str],
    ) -> Dict[str, Any]:
        pool = self._require_pool()
        aws_account_id = str(uuid.uuid4())

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    INSERT INTO aws_accounts (
                        id,
                        user_id,
                        account_id,
                        account_name,
                        role_arn,
                        external_id
                    )
                    VALUES ($1, $2, $3, $4, $5, $6)
                    ON CONFLICT (user_id, account_id)
                    DO UPDATE SET
                        account_name = EXCLUDED.account_name,
                        role_arn = EXCLUDED.role_arn,
                        external_id = EXCLUDED.external_id
                    RETURNING id, user_id, account_id, account_name, role_arn, external_id, created_at
                    """,
                    aws_account_id,
                    user_id,
                    account_id,
                    account_name,
                    role_arn,
                    external_id,
                )
                return self._serialize_aws_account(record)
        except Exception as exc:
            raise DatabaseOperationError("Failed to store the AWS account.") from exc

    async def list_aws_accounts_for_user(self, user_id: str) -> List[Dict[str, Any]]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                rows = await connection.fetch(
                    """
                    SELECT id, user_id, account_id, account_name, role_arn, external_id, created_at
                    FROM aws_accounts
                    WHERE user_id = $1
                    ORDER BY account_name ASC, account_id ASC
                    """,
                    user_id,
                )
                return [self._serialize_aws_account(row) for row in rows]
        except Exception as exc:
            raise DatabaseOperationError("Failed to load AWS accounts.") from exc

    async def get_aws_account_for_user(
        self,
        user_id: str,
        account_id: str,
    ) -> Optional[Dict[str, Any]]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                record = await connection.fetchrow(
                    """
                    SELECT id, user_id, account_id, account_name, role_arn, external_id, created_at
                    FROM aws_accounts
                    WHERE user_id = $1 AND account_id = $2
                    """,
                    user_id,
                    account_id,
                )
                if record is None:
                    return None
                return self._serialize_aws_account(record)
        except Exception as exc:
            raise DatabaseOperationError("Failed to load the AWS account.") from exc

    async def create_analysis(
        self,
        *,
        analysis_id: str,
        user_id: str,
        aws_account_id: Optional[str],
        region: Optional[str],
        status: str = "running",
    ) -> None:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                await connection.execute(
                    """
                    INSERT INTO analyses (
                        id,
                        user_id,
                        aws_account_id,
                        region,
                        resource_group,
                        resources_scanned,
                        issues_found,
                        estimated_savings,
                        analysis_result,
                        status
                    )
                    VALUES ($1, $2, $3, $4, NULL, 0, 0, NULL, NULL, $5)
                    """,
                    analysis_id,
                    user_id,
                    aws_account_id,
                    region,
                    status,
                )
        except Exception as exc:
            raise DatabaseOperationError("Failed to create the analysis record.") from exc

    async def complete_analysis(
        self,
        *,
        analysis_id: str,
        resources_scanned: int,
        issues_found: int,
        estimated_savings: Optional[str],
        analysis_result: Dict[str, Any],
        status: str = "complete",
    ) -> None:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                await connection.execute(
                    """
                    UPDATE analyses
                    SET resources_scanned = $2,
                        issues_found = $3,
                        estimated_savings = $4,
                        analysis_result = $5::jsonb,
                        status = $6
                    WHERE id = $1
                    """,
                    analysis_id,
                    resources_scanned,
                    issues_found,
                    estimated_savings,
                    json.dumps(analysis_result),
                    status,
                )
        except Exception as exc:
            raise DatabaseOperationError("Failed to store the completed analysis.") from exc

    async def fail_analysis(
        self,
        *,
        analysis_id: str,
        error_message: str,
    ) -> None:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                await connection.execute(
                    """
                    UPDATE analyses
                    SET status = 'failed',
                        analysis_result = $2::jsonb
                    WHERE id = $1
                    """,
                    analysis_id,
                    json.dumps({"error": error_message}),
                )
        except Exception as exc:
            raise DatabaseOperationError("Failed to mark the analysis as failed.") from exc

    async def get_user_history(self, user_id: str) -> List[Dict[str, Any]]:
        pool = self._require_pool()

        try:
            async with pool.acquire() as connection:
                rows = await connection.fetch(
                    """
                    SELECT
                        analyses.id,
                        analyses.user_id,
                        analyses.aws_account_id,
                        analyses.region,
                        analyses.resources_scanned,
                        analyses.issues_found,
                        analyses.estimated_savings,
                        analyses.analysis_result,
                        analyses.status,
                        analyses.created_at,
                        aws_accounts.account_name
                    FROM analyses
                    LEFT JOIN aws_accounts
                        ON aws_accounts.user_id = analyses.user_id
                       AND aws_accounts.account_id = analyses.aws_account_id
                    WHERE analyses.user_id = $1
                    ORDER BY analyses.created_at DESC
                    """,
                    user_id,
                )
                return [self._serialize_analysis(row) for row in rows]
        except Exception as exc:
            raise DatabaseOperationError("Failed to load analysis history.") from exc

    def _require_pool(self) -> asyncpg.pool.Pool:
        if self.pool is None:
            raise DatabaseOperationError("Database connection pool is not initialized.")
        return self.pool

    @staticmethod
    def _serialize_user(record: asyncpg.Record) -> Dict[str, Any]:
        return {
            "id": record["id"],
            "email": record["email"],
            "password_hash": record["password_hash"],
            "created_at": record["created_at"].isoformat(),
        }

    @staticmethod
    def _serialize_aws_account(record: asyncpg.Record) -> Dict[str, Any]:
        return {
            "id": record["id"],
            "user_id": record["user_id"],
            "account_id": record["account_id"],
            "account_name": record["account_name"],
            "role_arn": record["role_arn"],
            "external_id": record["external_id"],
            "created_at": record["created_at"].isoformat(),
        }

    @staticmethod
    def _serialize_analysis(record: asyncpg.Record) -> Dict[str, Any]:
        analysis_result = record["analysis_result"]
        if isinstance(analysis_result, str):
            analysis_result = json.loads(analysis_result)

        return {
            "id": record["id"],
            "user_id": record["user_id"],
            "aws_account_id": record["aws_account_id"],
            "account_name": record["account_name"],
            "region": record["region"],
            "resources_scanned": record["resources_scanned"],
            "issues_found": record["issues_found"],
            "estimated_savings": record["estimated_savings"],
            "analysis_result": analysis_result,
            "status": record["status"],
            "created_at": record["created_at"].isoformat(),
        }
