from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

from app.models import (
    AssessmentRecord,
    AuthTokenRecord,
    ProgressRecord,
    SessionRecord,
    UserRecord,
)
from app.storage.base import Storage

logger = logging.getLogger(__name__)
_KIND = re.compile(r"^[a-z][a-z0-9_]{1,50}$")


class FirestoreStorage(Storage):
    """Firestore-backed persistence for App Engine and other stateless runtimes.

    Platform records are kept in separate collections with normalized owner and
    organization fields. This avoids requiring a large set of composite indexes
    during the V3 launch while preserving clean module boundaries.
    """

    def __init__(self, project_id: str | None = None) -> None:
        self.project_id = project_id
        self._client: Any = None
        self._health_lock = threading.Lock()
        self._health_checked_at = 0.0
        self._health_cache: dict[str, Any] | None = None

    @property
    def client(self) -> Any:
        if self._client is None:
            from google.cloud import firestore

            self._client = firestore.Client(project=self.project_id)
        return self._client

    def initialize(self) -> None:
        _ = self.client

    def health(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._health_lock:
            if self._health_cache is not None and now - self._health_checked_at < 30:
                return dict(self._health_cache)
            try:
                next(self.client.collection("_ai_advantage_health").limit(1).stream(), None)
                result = {"ok": True, "backend": "firestore", "project": self.client.project}
            except Exception as exc:  # pragma: no cover - environment-dependent
                logger.exception("Firestore health check failed")
                result = {"ok": False, "backend": "firestore", "error": type(exc).__name__}
            self._health_checked_at = now
            self._health_cache = result
            return dict(result)

    # Users -----------------------------------------------------------------------
    @staticmethod
    def _user_from_snapshot(snapshot: Any) -> UserRecord | None:
        if not snapshot.exists:
            return None
        data = snapshot.to_dict() or {}
        data["id"] = snapshot.id
        return UserRecord.model_validate(data)

    def get_user_by_email(self, email: str) -> UserRecord | None:
        from app.auth import user_id_from_email

        return self.get_user_by_id(user_id_from_email(email))

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        return self._user_from_snapshot(self.client.collection("users").document(user_id).get())

    def create_user(self, user: UserRecord) -> UserRecord:
        from google.api_core.exceptions import AlreadyExists

        payload = user.model_dump(mode="json")
        payload.pop("id", None)
        try:
            self.client.collection("users").document(user.id).create(payload)
        except AlreadyExists as exc:
            raise ValueError("An account already exists for this email.") from exc
        return user

    def update_user(self, user: UserRecord) -> UserRecord:
        payload = user.model_dump(mode="json")
        payload.pop("id", None)
        self.client.collection("users").document(user.id).set(payload, merge=False)
        return user

    def list_users(self, limit: int = 200) -> list[UserRecord]:
        from google.cloud import firestore

        query = self.client.collection("users").order_by(
            "created_at", direction=firestore.Query.DESCENDING
        ).limit(max(1, min(limit, 1000)))
        result: list[UserRecord] = []
        for doc in query.stream():
            user = self._user_from_snapshot(doc)
            if user:
                result.append(user)
        return result

    def delete_user(self, user_id: str) -> None:
        user_ref = self.client.collection("users").document(user_id)
        for subcollection in ("assessments", "progress"):
            for doc in user_ref.collection(subcollection).stream():
                doc.reference.delete()
        for collection in ("sessions", "auth_tokens"):
            for doc in self.client.collection(collection).where("user_id", "==", user_id).stream():
                doc.reference.delete()
        for kind in (
            "passport_evidence",
            "passport_shares",
            "lab_attempts",
            "consultants",
            "bookings",
            "endorsements",
            "organizations",
            "organization_invites",
            "memberships",
            "assignments",
            "audit_events",
            "email_outbox",
        ):
            for doc in self._collection(kind).where("_owner_id", "==", user_id).stream():
                doc.reference.delete()
        user_ref.delete()

    # Assessments -----------------------------------------------------------------
    def save_assessment(self, user_id: str, record: AssessmentRecord) -> None:
        payload = record.model_dump(mode="json")
        payload.pop("id", None)
        payload["user_id"] = user_id
        self.client.collection("users").document(user_id).collection("assessments").document(record.id).set(payload)

    @staticmethod
    def _assessment_from_snapshot(snapshot: Any) -> AssessmentRecord:
        data = snapshot.to_dict() or {}
        data["id"] = snapshot.id
        return AssessmentRecord.model_validate(data)

    def get_assessment(self, user_id: str, assessment_id: str) -> AssessmentRecord | None:
        snapshot = self.client.collection("users").document(user_id).collection("assessments").document(assessment_id).get()
        return self._assessment_from_snapshot(snapshot) if snapshot.exists else None

    def list_assessments(self, user_id: str, limit: int = 20) -> list[AssessmentRecord]:
        from google.cloud import firestore

        query = self.client.collection("users").document(user_id).collection("assessments").order_by(
            "created_at", direction=firestore.Query.DESCENDING
        ).limit(max(1, min(limit, 1000)))
        return [self._assessment_from_snapshot(doc) for doc in query.stream()]

    def save_progress(self, user_id: str, record: ProgressRecord) -> None:
        payload = record.model_dump(mode="json")
        payload["user_id"] = user_id
        self.client.collection("users").document(user_id).collection("progress").document(record.assessment_id).set(payload)

    def get_progress(self, user_id: str, assessment_id: str) -> ProgressRecord | None:
        snapshot = self.client.collection("users").document(user_id).collection("progress").document(assessment_id).get()
        if not snapshot.exists:
            return None
        payload = snapshot.to_dict() or {}
        payload["assessment_id"] = assessment_id
        payload["user_id"] = user_id
        return ProgressRecord.model_validate(payload)

    def save_feedback(self, user_id: str | None, payload: dict[str, Any]) -> None:
        self.client.collection("feedback").document().set({"user_id": user_id, **payload})

    def list_feedback(self, limit: int = 500) -> list[dict[str, Any]]:
        from google.cloud import firestore

        query = self.client.collection("feedback").order_by(
            "created_at", direction=firestore.Query.DESCENDING
        ).limit(max(1, min(limit, 5000)))
        return [doc.to_dict() or {} for doc in query.stream()]

    # Sessions and tokens ----------------------------------------------------------
    def save_session(self, record: SessionRecord) -> None:
        self.client.collection("sessions").document(record.id).set(record.model_dump(mode="json"))

    def get_session(self, session_id: str) -> SessionRecord | None:
        snapshot = self.client.collection("sessions").document(session_id).get()
        return SessionRecord.model_validate(snapshot.to_dict()) if snapshot.exists else None

    def list_sessions(self, user_id: str) -> list[SessionRecord]:
        docs = self.client.collection("sessions").where("user_id", "==", user_id).stream()
        result = [SessionRecord.model_validate(doc.to_dict()) for doc in docs]
        return sorted(result, key=lambda item: item.created_at, reverse=True)

    def revoke_session(self, user_id: str, session_id: str) -> None:
        ref = self.client.collection("sessions").document(session_id)
        snapshot = ref.get()
        if not snapshot.exists:
            return
        record = SessionRecord.model_validate(snapshot.to_dict())
        if record.user_id != user_id:
            return
        ref.update({"revoked_at": datetime.now(timezone.utc).isoformat()})

    def revoke_user_sessions(self, user_id: str, except_session_id: str | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        for doc in self.client.collection("sessions").where("user_id", "==", user_id).stream():
            if doc.id != except_session_id:
                doc.reference.update({"revoked_at": now})

    def save_auth_token(self, record: AuthTokenRecord) -> None:
        self.client.collection("auth_tokens").document(record.id).set(record.model_dump(mode="json"))

    def get_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None:
        docs = self.client.collection("auth_tokens").where("token_hash", "==", token_hash).limit(5).stream()
        for doc in docs:
            payload = doc.to_dict() or {}
            if payload.get("purpose") == purpose:
                return AuthTokenRecord.model_validate(payload)
        return None

    def claim_auth_token(self, token_hash: str, purpose: str) -> AuthTokenRecord | None:
        from google.cloud import firestore

        docs = list(
            self.client.collection("auth_tokens")
            .where("token_hash", "==", token_hash)
            .limit(5)
            .stream()
        )
        reference = next(
            (doc.reference for doc in docs if (doc.to_dict() or {}).get("purpose") == purpose),
            None,
        )
        if reference is None:
            return None

        transaction = self.client.transaction()

        @firestore.transactional
        def claim(txn: Any) -> AuthTokenRecord | None:
            snapshot = reference.get(transaction=txn)
            if not snapshot.exists:
                return None
            record = AuthTokenRecord.model_validate(snapshot.to_dict() or {})
            claimed_at = datetime.now(timezone.utc)
            if record.purpose != purpose or record.consumed_at is not None or record.expires_at <= claimed_at:
                return None
            updated = record.model_copy(update={"consumed_at": claimed_at})
            txn.set(reference, updated.model_dump(mode="json"), merge=False)
            return updated

        return claim(transaction)

    def consume_auth_token(self, token_id: str) -> None:
        self.client.collection("auth_tokens").document(token_id).update(
            {"consumed_at": datetime.now(timezone.utc).isoformat()}
        )

    def consume_user_auth_tokens(self, user_id: str, purpose: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        batch = self.client.batch()
        changed = 0
        docs = self.client.collection("auth_tokens").where("user_id", "==", user_id).stream()
        for doc in docs:
            payload = doc.to_dict() or {}
            if payload.get("purpose") == purpose and not payload.get("consumed_at"):
                batch.update(doc.reference, {"consumed_at": now})
                changed += 1
                if changed % 400 == 0:
                    batch.commit()
                    batch = self.client.batch()
        if changed % 400:
            batch.commit()

    # Generic entities -------------------------------------------------------------
    def _collection(self, kind: str) -> Any:
        if not _KIND.fullmatch(kind):
            raise ValueError("Invalid entity kind.")
        return self.client.collection(f"platform_{kind}")

    @staticmethod
    def _owner(payload: dict[str, Any]) -> str | None:
        value = payload.get("user_id") or payload.get("owner_user_id") or payload.get("updated_by")
        return str(value) if value else None

    @staticmethod
    def _org(payload: dict[str, Any]) -> str | None:
        value = payload.get("organization_id") or payload.get("org_id")
        return str(value) if value else None

    @staticmethod
    def _strip_meta(payload: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in payload.items() if not key.startswith("_")}

    def save_entity(self, kind: str, entity_id: str, payload: dict[str, Any]) -> None:
        normalized = dict(payload)
        normalized.setdefault("id", entity_id)
        normalized["_owner_id"] = self._owner(normalized)
        normalized["_org_id"] = self._org(normalized)
        normalized["_updated_at"] = str(normalized.get("updated_at") or normalized.get("created_at") or datetime.now(timezone.utc).isoformat())
        self._collection(kind).document(entity_id).set(normalized)

    def get_entity(self, kind: str, entity_id: str) -> dict[str, Any] | None:
        snapshot = self._collection(kind).document(entity_id).get()
        return self._strip_meta(snapshot.to_dict() or {}) if snapshot.exists else None

    def delete_entity(self, kind: str, entity_id: str) -> None:
        self._collection(kind).document(entity_id).delete()

    def list_entities(
        self,
        kind: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int = 200,
        newest_first: bool = True,
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        query = self._collection(kind)
        indexed_candidates = (
            ("user_id", "_owner_id"),
            ("owner_user_id", "_owner_id"),
            ("organization_id", "_org_id"),
            ("org_id", "_org_id"),
            ("status", "status"),
        )
        for key, field in indexed_candidates:
            if key in filters and filters[key] is not None:
                query = query.where(field, "==", filters[key])
                break
        docs = query.limit(max(1, min(max(limit * 5, 500), 5000))).stream()
        items = [self._strip_meta(doc.to_dict() or {}) for doc in docs]
        for key, expected in filters.items():
            items = [item for item in items if item.get(key) == expected]
        items.sort(
            key=lambda item: str(item.get("updated_at") or item.get("created_at") or ""),
            reverse=newest_first,
        )
        return items[: max(1, min(limit, 1000))]

    # Durable quota counters -------------------------------------------------------
    @staticmethod
    def _quota_document_id(key: str, period: str) -> str:
        return f"{key}:{period}".replace("/", "_")

    def consume_quotas(
        self,
        entries: list[tuple[str, str, int, int]],
    ) -> dict[tuple[str, str], int]:
        from google.cloud import firestore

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

        refs = [
            self.client.collection("quota_counters").document(self._quota_document_id(key, period))
            for key, period, _, _ in normalized
        ]
        transaction = self.client.transaction()

        @firestore.transactional
        def update_in_transaction(transaction: Any) -> dict[tuple[str, str], int]:
            snapshots = [ref.get(transaction=transaction) for ref in refs]
            updates: dict[tuple[str, str], int] = {}
            for (key, period, limit, amount), snapshot in zip(normalized, snapshots, strict=True):
                used = int((snapshot.to_dict() or {}).get("used", 0)) if snapshot.exists else 0
                if used + amount > limit:
                    raise ValueError("quota_exceeded")
                updates[(key, period)] = used + amount
            changed_at = datetime.now(timezone.utc).isoformat()
            for ref, (key, period, _, _) in zip(refs, normalized, strict=True):
                transaction.set(
                    ref,
                    {
                        "counter_key": key,
                        "period": period,
                        "used": updates[(key, period)],
                        "updated_at": changed_at,
                    },
                )
            return updates

        return update_in_transaction(transaction)

    def quota_usage(self, key: str, period: str) -> int:
        ref = self.client.collection("quota_counters").document(self._quota_document_id(key, period))
        snapshot = ref.get()
        return int((snapshot.to_dict() or {}).get("used", 0)) if snapshot.exists else 0
