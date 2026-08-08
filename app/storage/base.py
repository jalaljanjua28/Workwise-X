from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.models import (
    AssessmentRecord,
    AuthTokenRecord,
    ProgressRecord,
    SessionRecord,
    UserRecord,
)


class Storage(ABC):
    """Persistence contract shared by SQLite development and Firestore production.

    V3 retains the explicit V2 methods and adds a small generic entity API. The
    generic API keeps new platform modules consistent without coupling route code
    to either database implementation.
    """

    @abstractmethod
    def initialize(self) -> None: ...

    @abstractmethod
    def health(self) -> dict[str, Any]: ...

    # Users and account lifecycle -------------------------------------------------
    @abstractmethod
    def get_user_by_email(self, email: str) -> UserRecord | None: ...

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> UserRecord | None: ...

    @abstractmethod
    def create_user(self, user: UserRecord) -> UserRecord: ...

    @abstractmethod
    def update_user(self, user: UserRecord) -> UserRecord: ...

    @abstractmethod
    def list_users(self, limit: int = 200) -> list[UserRecord]: ...

    @abstractmethod
    def delete_user(self, user_id: str) -> None: ...

    # V2 assessment and action workspace -----------------------------------------
    @abstractmethod
    def save_assessment(self, user_id: str, record: AssessmentRecord) -> None: ...

    @abstractmethod
    def get_assessment(self, user_id: str, assessment_id: str) -> AssessmentRecord | None: ...

    @abstractmethod
    def list_assessments(self, user_id: str, limit: int = 20) -> list[AssessmentRecord]: ...

    @abstractmethod
    def save_progress(self, user_id: str, record: ProgressRecord) -> None: ...

    @abstractmethod
    def get_progress(self, user_id: str, assessment_id: str) -> ProgressRecord | None: ...

    @abstractmethod
    def save_feedback(self, user_id: str | None, payload: dict[str, Any]) -> None: ...

    @abstractmethod
    def list_feedback(self, limit: int = 500) -> list[dict[str, Any]]: ...

    # Server-side sessions and one-time account tokens ----------------------------
    @abstractmethod
    def save_session(self, record: SessionRecord) -> None: ...

    @abstractmethod
    def get_session(self, session_id: str) -> SessionRecord | None: ...

    @abstractmethod
    def list_sessions(self, user_id: str) -> list[SessionRecord]: ...

    @abstractmethod
    def revoke_session(self, user_id: str, session_id: str) -> None: ...

    @abstractmethod
    def revoke_user_sessions(self, user_id: str, except_session_id: str | None = None) -> None: ...

    @abstractmethod
    def save_auth_token(self, record: AuthTokenRecord) -> None: ...

    @abstractmethod
    def get_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None: ...

    @abstractmethod
    def claim_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None:
        """Atomically consume and return a valid one-time account token."""

    @abstractmethod
    def consume_auth_token(self, token_id: str) -> None: ...

    @abstractmethod
    def consume_user_auth_tokens(self, user_id: str, purpose: str) -> None: ...

    # Generic platform records -----------------------------------------------------
    @abstractmethod
    def save_entity(self, kind: str, entity_id: str, payload: dict[str, Any]) -> None: ...

    @abstractmethod
    def get_entity(self, kind: str, entity_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def delete_entity(self, kind: str, entity_id: str) -> None: ...

    @abstractmethod
    def list_entities(
        self,
        kind: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int = 200,
        newest_first: bool = True,
    ) -> list[dict[str, Any]]: ...

    # Durable cross-instance quotas ------------------------------------------------
    @abstractmethod
    def consume_quotas(
        self,
        entries: list[tuple[str, str, int, int]],
    ) -> dict[tuple[str, str], int]:
        """Atomically consume one or more quota counters.

        Each entry is ``(key, period, limit, amount)``. Either every counter is
        incremented or none is, preventing partial usage charges when a global
        ceiling and an identity ceiling are checked together.
        """
        ...

    def consume_quota(
        self,
        key: str,
        period: str,
        *,
        limit: int,
        amount: int = 1,
    ) -> int:
        return self.consume_quotas([(key, period, limit, amount)])[(key, period)]

    @abstractmethod
    def quota_usage(self, key: str, period: str) -> int: ...
