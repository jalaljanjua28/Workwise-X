from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status

from app.config import Settings
from app.models import UsageSnapshot
from app.storage.base import Storage


class QuotaService:
    """Durable user and global operation ceilings shared across stateless instances."""

    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage

    @staticmethod
    def _month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    @staticmethod
    def _day() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def limits(self) -> dict[str, int]:
        return {
            "assessment": self.settings.monthly_assessment_quota,
            "consult": self.settings.monthly_consult_quota,
            "realtime_session": self.settings.monthly_realtime_session_quota,
        }

    def consume(self, identity: str, operation: str) -> int:
        limits = self.limits()
        if operation not in limits:
            raise ValueError(f"Unknown quota operation: {operation}")
        identity_key = f"identity:{identity}:{operation}"
        month = self._month()
        try:
            used = self.storage.consume_quotas(
                [
                    (identity_key, month, limits[operation], 1),
                    ("global:ai-operations", self._day(), self.settings.daily_global_ai_operation_limit, 1),
                ]
            )
            return used[(identity_key, month)]
        except ValueError as exc:
            if str(exc) != "quota_exceeded":
                raise
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "This operation has reached its configured usage ceiling. "
                    "Try again in the next quota period or contact the platform administrator."
                ),
            ) from exc

    def snapshot(self, identity: str) -> UsageSnapshot:
        period = self._month()
        values = {
            operation: self.storage.quota_usage(f"identity:{identity}:{operation}", period)
            for operation in self.limits()
        }
        return UsageSnapshot(period=period, limits=self.limits(), **values)
