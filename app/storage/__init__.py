from __future__ import annotations

from app.config import Settings
from app.storage.base import Storage
from app.storage.local import LocalStorage


def build_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "firestore":
        # Keep local development and package verification independent of the
        # optional Google client import. Production installs the pinned client.
        from app.storage.firestore import FirestoreStorage

        return FirestoreStorage(project_id=settings.google_cloud_project)
    return LocalStorage(settings.local_db_path)


__all__ = ["Storage", "build_storage", "LocalStorage"]
