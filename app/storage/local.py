from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.models import (
    AssessmentRecord,
    AuthTokenRecord,
    ProgressRecord,
    SessionRecord,
    UserRecord,
)
from app.storage.base import Storage


def _utc_text(value: datetime) -> str:
    """Match Pydantic JSON datetime formatting for sortable SQLite columns."""

    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class LocalStorage(Storage):
    """SQLite storage for local development and automated tests.

    Production uses Firestore because the application runs on stateless
    instances. Schema upgrades are additive so V1/V2 local databases can be
    opened by V3.
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = str(Path(db_path))
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 30000")
        return conn

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            if write:
                conn.commit()
        except Exception:
            if write:
                conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
        return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}

    @classmethod
    def _ensure_column(cls, conn: sqlite3.Connection, table: str, definition: str) -> None:
        name = definition.split()[0]
        if name not in cls._columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")

    def initialize(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self._connection(write=True) as conn:
            conn.executescript(
                """
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS assessments (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    profile_json TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    generated_by TEXT NOT NULL,
                    generation_warning TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_assessments_user_created
                    ON assessments(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS progress (
                    assessment_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(assessment_id, user_id),
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    assessment_id TEXT,
                    helpful INTEGER NOT NULL,
                    note TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_feedback_created ON feedback(created_at DESC);
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    revoked_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id, created_at DESC);
                CREATE TABLE IF NOT EXISTS auth_tokens (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    consumed_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_auth_tokens_hash ON auth_tokens(token_hash, purpose);
                CREATE TABLE IF NOT EXISTS entities (
                    kind TEXT NOT NULL,
                    id TEXT NOT NULL,
                    owner_id TEXT,
                    org_id TEXT,
                    status TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY(kind, id)
                );
                CREATE INDEX IF NOT EXISTS idx_entities_kind_owner ON entities(kind, owner_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_entities_kind_org ON entities(kind, org_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_entities_kind_status ON entities(kind, status, updated_at DESC);
                CREATE TABLE IF NOT EXISTS quota_counters (
                    counter_key TEXT NOT NULL,
                    period TEXT NOT NULL,
                    used INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(counter_key, period)
                );
                """
            )
            for definition in (
                "role TEXT NOT NULL DEFAULT 'user'",
                "email_verified INTEGER NOT NULL DEFAULT 0",
                "email_verified_at TEXT",
                "status TEXT NOT NULL DEFAULT 'active'",
                "consent_version TEXT NOT NULL DEFAULT 'legacy'",
                "privacy_version TEXT NOT NULL DEFAULT 'legacy'",
                "updated_at TEXT",
                "last_login_at TEXT",
                "auth_generation INTEGER NOT NULL DEFAULT 0",
            ):
                self._ensure_column(conn, "users", definition)
            self._ensure_column(conn, "feedback", "payload_json TEXT")

    def health(self) -> dict[str, Any]:
        try:
            with self._connection() as conn:
                conn.execute("SELECT 1").fetchone()
            return {"ok": True, "backend": "local"}
        except Exception as exc:  # pragma: no cover - exceptional local environment
            return {"ok": False, "backend": "local", "error": type(exc).__name__}

    # Users -----------------------------------------------------------------------
    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserRecord:
        data = dict(row)
        data["email_verified"] = bool(data.get("email_verified", 0))
        return UserRecord.model_validate(data)

    def get_user_by_email(self, email: str) -> UserRecord | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?",
                (email.strip().casefold(),),
            ).fetchone()
        return self._row_to_user(row) if row else None

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_user(row) if row else None

    def create_user(self, user: UserRecord) -> UserRecord:
        data = user.model_dump(mode="json")
        with self._lock, self._connection(write=True) as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO users(
                        id, name, email, password_hash, created_at, role,
                        email_verified, email_verified_at, status,
                        consent_version, privacy_version, updated_at, last_login_at, auth_generation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user.id,
                        user.name,
                        str(user.email),
                        user.password_hash,
                        data["created_at"],
                        user.role,
                        1 if user.email_verified else 0,
                        data.get("email_verified_at"),
                        user.status,
                        user.consent_version,
                        user.privacy_version,
                        data.get("updated_at"),
                        data.get("last_login_at"),
                        user.auth_generation,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("An account already exists for this email.") from exc
        return user

    def update_user(self, user: UserRecord) -> UserRecord:
        data = user.model_dump(mode="json")
        with self._lock, self._connection(write=True) as conn:
            result = conn.execute(
                """
                UPDATE users SET name = ?, email = ?, password_hash = ?, role = ?,
                    email_verified = ?, email_verified_at = ?, status = ?,
                    consent_version = ?, privacy_version = ?, updated_at = ?,
                    last_login_at = ?, auth_generation = ? WHERE id = ?
                """,
                (
                    user.name,
                    str(user.email),
                    user.password_hash,
                    user.role,
                    1 if user.email_verified else 0,
                    data.get("email_verified_at"),
                    user.status,
                    user.consent_version,
                    user.privacy_version,
                    data.get("updated_at"),
                    data.get("last_login_at"),
                    user.auth_generation,
                    user.id,
                ),
            )
            if result.rowcount != 1:
                raise ValueError("User not found.")
        return user

    def list_users(self, limit: int = 200) -> list[UserRecord]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM users ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 1000)),),
            ).fetchall()
        return [self._row_to_user(row) for row in rows]

    def delete_user(self, user_id: str) -> None:
        with self._lock, self._connection(write=True) as conn:
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.execute("DELETE FROM entities WHERE owner_id = ?", (user_id,))

    # Assessments -----------------------------------------------------------------
    def save_assessment(self, user_id: str, record: AssessmentRecord) -> None:
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO assessments(
                    id, user_id, profile_json, report_json, generated_by,
                    generation_warning, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    user_id,
                    record.profile.model_dump_json(),
                    record.report.model_dump_json(),
                    record.generated_by,
                    record.generation_warning,
                    record.created_at.isoformat(),
                ),
            )

    @staticmethod
    def _row_to_assessment(row: sqlite3.Row) -> AssessmentRecord:
        return AssessmentRecord.model_validate(
            {
                "id": row["id"],
                "user_id": row["user_id"],
                "profile": json.loads(row["profile_json"]),
                "report": json.loads(row["report_json"]),
                "generated_by": row["generated_by"],
                "generation_warning": row["generation_warning"],
                "created_at": row["created_at"],
            }
        )

    def get_assessment(self, user_id: str, assessment_id: str) -> AssessmentRecord | None:
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT id, user_id, profile_json, report_json, generated_by,
                       generation_warning, created_at
                FROM assessments WHERE user_id = ? AND id = ?
                """,
                (user_id, assessment_id),
            ).fetchone()
        return self._row_to_assessment(row) if row else None

    def list_assessments(self, user_id: str, limit: int = 20) -> list[AssessmentRecord]:
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, profile_json, report_json, generated_by,
                       generation_warning, created_at
                FROM assessments WHERE user_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (user_id, max(1, min(limit, 1000))),
            ).fetchall()
        return [self._row_to_assessment(row) for row in rows]

    def save_progress(self, user_id: str, record: ProgressRecord) -> None:
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO progress(assessment_id, user_id, payload_json, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    record.assessment_id,
                    user_id,
                    record.model_dump_json(),
                    record.updated_at.isoformat(),
                ),
            )

    def get_progress(self, user_id: str, assessment_id: str) -> ProgressRecord | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM progress WHERE user_id = ? AND assessment_id = ?",
                (user_id, assessment_id),
            ).fetchone()
        if not row:
            return None
        return ProgressRecord.model_validate(json.loads(row["payload_json"]))

    def save_feedback(self, user_id: str | None, payload: dict[str, Any]) -> None:
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO feedback(user_id, assessment_id, helpful, note, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    payload.get("assessment_id"),
                    1 if payload.get("helpful") else 0,
                    str(payload.get("note", ""))[:1000],
                    payload["created_at"],
                    json.dumps(payload, ensure_ascii=False, default=str),
                ),
            )

    def list_feedback(self, limit: int = 500) -> list[dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM feedback ORDER BY created_at DESC LIMIT ?",
                (max(1, min(limit, 5000)),),
            ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            if row["payload_json"]:
                payload = json.loads(row["payload_json"])
            else:
                payload = {
                    "assessment_id": row["assessment_id"],
                    "helpful": bool(row["helpful"]),
                    "note": row["note"],
                    "created_at": row["created_at"],
                }
            payload["user_id"] = row["user_id"]
            result.append(payload)
        return result

    # Sessions and tokens ----------------------------------------------------------
    def save_session(self, record: SessionRecord) -> None:
        data = record.model_dump(mode="json")
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sessions(
                    id, user_id, payload_json, created_at, expires_at,
                    last_seen_at, revoked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.user_id,
                    record.model_dump_json(),
                    data["created_at"],
                    data["expires_at"],
                    data["last_seen_at"],
                    data.get("revoked_at"),
                ),
            )

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        return SessionRecord.model_validate(json.loads(row["payload_json"])) if row else None

    def list_sessions(self, user_id: str) -> list[SessionRecord]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM sessions WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ).fetchall()
        return [SessionRecord.model_validate(json.loads(row["payload_json"])) for row in rows]

    def revoke_session(self, user_id: str, session_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connection(write=True) as conn:
            row = conn.execute(
                "SELECT payload_json FROM sessions WHERE id = ? AND user_id = ?",
                (session_id, user_id),
            ).fetchone()
            if not row:
                return
            record = SessionRecord.model_validate(json.loads(row["payload_json"]))
            updated = record.model_copy(update={"revoked_at": datetime.now(timezone.utc)})
            conn.execute(
                "UPDATE sessions SET payload_json = ?, revoked_at = ? WHERE id = ?",
                (updated.model_dump_json(), now, session_id),
            )

    def revoke_user_sessions(self, user_id: str, except_session_id: str | None = None) -> None:
        for record in self.list_sessions(user_id):
            if record.id != except_session_id and record.revoked_at is None:
                self.revoke_session(user_id, record.id)

    def save_auth_token(self, record: AuthTokenRecord) -> None:
        data = record.model_dump(mode="json")
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO auth_tokens(
                    id, user_id, purpose, token_hash, payload_json, expires_at, consumed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.user_id,
                    record.purpose,
                    record.token_hash,
                    record.model_dump_json(),
                    data["expires_at"],
                    data.get("consumed_at"),
                ),
            )

    def get_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM auth_tokens WHERE token_hash = ? AND purpose = ?",
                (token_hash, purpose),
            ).fetchone()
        return AuthTokenRecord.model_validate(json.loads(row["payload_json"])) if row else None

    def claim_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None:
        now = datetime.now(timezone.utc)
        now_text = _utc_text(now)
        with self._lock, self._connection(write=True) as conn:
            row = conn.execute(
                """
                SELECT id, payload_json FROM auth_tokens
                WHERE token_hash = ? AND purpose = ? AND consumed_at IS NULL AND expires_at > ?
                """,
                (token_hash, purpose, now_text),
            ).fetchone()
            if not row:
                return None
            record = AuthTokenRecord.model_validate(json.loads(row["payload_json"]))
            updated = record.model_copy(update={"consumed_at": now})
            cursor = conn.execute(
                """
                UPDATE auth_tokens SET payload_json = ?, consumed_at = ?
                WHERE id = ? AND consumed_at IS NULL AND expires_at > ?
                """,
                (updated.model_dump_json(), now_text, row["id"], now_text),
            )
            return updated if cursor.rowcount == 1 else None

    def consume_auth_token(self, token_id: str) -> None:
        now = datetime.now(timezone.utc)
        with self._lock, self._connection(write=True) as conn:
            row = conn.execute(
                "SELECT payload_json FROM auth_tokens WHERE id = ?",
                (token_id,),
            ).fetchone()
            if not row:
                return
            record = AuthTokenRecord.model_validate(json.loads(row["payload_json"]))
            updated = record.model_copy(update={"consumed_at": now})
            conn.execute(
                "UPDATE auth_tokens SET payload_json = ?, consumed_at = ? WHERE id = ?",
                (updated.model_dump_json(), _utc_text(now), token_id),
            )

    def consume_user_auth_tokens(self, user_id: str, purpose: str) -> None:
        now = datetime.now(timezone.utc)
        with self._lock, self._connection(write=True) as conn:
            rows = conn.execute(
                """
                SELECT id, payload_json FROM auth_tokens
                WHERE user_id = ? AND purpose = ? AND consumed_at IS NULL
                """,
                (user_id, purpose),
            ).fetchall()
            for row in rows:
                record = AuthTokenRecord.model_validate(json.loads(row["payload_json"]))
                updated = record.model_copy(update={"consumed_at": now})
                conn.execute(
                    "UPDATE auth_tokens SET payload_json = ?, consumed_at = ? WHERE id = ? AND consumed_at IS NULL",
                    (updated.model_dump_json(), _utc_text(now), row["id"]),
                )

    # Generic entities -------------------------------------------------------------
    @staticmethod
    def _entity_columns(payload: dict[str, Any]) -> tuple[str | None, str | None, str | None, str, str]:
        owner_id = payload.get("user_id") or payload.get("owner_user_id") or payload.get("updated_by")
        org_id = payload.get("organization_id") or payload.get("org_id")
        status = payload.get("status")
        now = datetime.now(timezone.utc).isoformat()
        created_at = str(payload.get("created_at") or now)
        updated_at = str(payload.get("updated_at") or created_at)
        return (
            str(owner_id) if owner_id else None,
            str(org_id) if org_id else None,
            str(status) if status else None,
            created_at,
            updated_at,
        )

    def save_entity(self, kind: str, entity_id: str, payload: dict[str, Any]) -> None:
        normalized = dict(payload)
        normalized.setdefault("id", entity_id)
        owner_id, org_id, status_value, created_at, updated_at = self._entity_columns(normalized)
        with self._lock, self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO entities(kind, id, owner_id, org_id, status, created_at, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(kind, id) DO UPDATE SET
                    owner_id=excluded.owner_id,
                    org_id=excluded.org_id,
                    status=excluded.status,
                    updated_at=excluded.updated_at,
                    payload_json=excluded.payload_json
                """,
                (
                    kind,
                    entity_id,
                    owner_id,
                    org_id,
                    status_value,
                    created_at,
                    updated_at,
                    json.dumps(normalized, ensure_ascii=False, default=str),
                ),
            )

    def get_entity(self, kind: str, entity_id: str) -> dict[str, Any] | None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM entities WHERE kind = ? AND id = ?",
                (kind, entity_id),
            ).fetchone()
        return json.loads(row["payload_json"]) if row else None

    def delete_entity(self, kind: str, entity_id: str) -> None:
        with self._lock, self._connection(write=True) as conn:
            conn.execute("DELETE FROM entities WHERE kind = ? AND id = ?", (kind, entity_id))

    def list_entities(
        self,
        kind: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int = 200,
        newest_first: bool = True,
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        clauses = ["kind = ?"]
        params: list[Any] = [kind]
        indexed_map = {
            "user_id": "owner_id",
            "owner_user_id": "owner_id",
            "organization_id": "org_id",
            "org_id": "org_id",
            "status": "status",
        }
        for key, column in indexed_map.items():
            if key in filters and filters[key] is not None:
                clauses.append(f"{column} = ?")
                params.append(str(filters[key]))
        order = "DESC" if newest_first else "ASC"
        fetch_limit = max(1, min(max(limit * 5, 500), 5000))
        params.append(fetch_limit)
        with self._connection() as conn:
            rows = conn.execute(
                f"SELECT payload_json FROM entities WHERE {' AND '.join(clauses)} ORDER BY updated_at {order} LIMIT ?",
                params,
            ).fetchall()
        items = [json.loads(row["payload_json"]) for row in rows]
        for key, expected in filters.items():
            items = [item for item in items if item.get(key) == expected]
        return items[: max(1, min(limit, 1000))]

    # Durable quota counters -------------------------------------------------------
    def consume_quotas(
        self,
        entries: list[tuple[str, str, int, int]],
    ) -> dict[tuple[str, str], int]:
        if not entries:
            return {}
        normalized: list[tuple[str, str, int, int]] = []
        seen: set[tuple[str, str]] = set()
        for key, period, limit, amount in entries:
            if amount < 1 or limit < 0:
                raise ValueError("Quota amount must be positive and limit non-negative.")
            identity = (key, period)
            if identity in seen:
                raise ValueError("Duplicate quota counter in one atomic operation.")
            seen.add(identity)
            normalized.append((key, period, limit, amount))

        now = datetime.now(timezone.utc).isoformat()
        updates: dict[tuple[str, str], int] = {}
        with self._lock, self._connection(write=True) as conn:
            for key, period, limit, amount in normalized:
                row = conn.execute(
                    "SELECT used FROM quota_counters WHERE counter_key = ? AND period = ?",
                    (key, period),
                ).fetchone()
                used = int(row["used"]) if row else 0
                if used + amount > limit:
                    raise ValueError("quota_exceeded")
                updates[(key, period)] = used + amount
            for (key, period), new_value in updates.items():
                conn.execute(
                    """
                    INSERT INTO quota_counters(counter_key, period, used, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(counter_key, period) DO UPDATE SET
                        used=excluded.used, updated_at=excluded.updated_at
                    """,
                    (key, period, new_value, now),
                )
        return updates

    def quota_usage(self, key: str, period: str) -> int:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT used FROM quota_counters WHERE counter_key = ? AND period = ?",
                (key, period),
            ).fetchone()
        return int(row["used"]) if row else 0
