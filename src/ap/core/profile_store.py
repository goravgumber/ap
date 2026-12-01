"""Low-level on-disk storage for profile directories and metadata."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ap.security.permissions import atomic_write_json, restrict_dir_permissions
from ap.utils.paths import AppPaths


@dataclass
class ProfileMetadata:
    """Metadata persisted in `<AP_DATA>/profiles/<name>/profile.json` (no secrets)."""

    name: str
    email: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_used: str | None = None
    quota: dict[str, Any] | None = None
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "email": self.email,
            "created_at": self.created_at,
            "last_used": self.last_used,
            "quota": self.quota,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> ProfileMetadata:
        return cls(
            name=name,
            email=data.get("email"),
            created_at=data.get("created_at") or datetime.now(timezone.utc).isoformat(),
            last_used=data.get("last_used"),
            quota=data.get("quota") if isinstance(data.get("quota"), dict) else None,
            notes=data.get("notes"),
        )


class ProfileStore:
    """Handles reading/writing profile directories and `profile.json`."""

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths

    def list_names(self) -> list[str]:
        if not self.paths.profiles_dir.exists():
            return []
        return sorted(
            d.name
            for d in self.paths.profiles_dir.iterdir()
            if d.is_dir() and not d.name.startswith(".")
        )

    def exists(self, name: str) -> bool:
        try:
            return self.paths.profile_dir(name).is_dir()
        except ValueError:
            return False

    def create_dirs(self, name: str) -> Path:
        pdir = self.paths.profile_dir(name)
        home_dir = self.paths.profile_home_dir(name)
        pdir.mkdir(parents=True, exist_ok=True)
        home_dir.mkdir(parents=True, exist_ok=True)
        restrict_dir_permissions(pdir)
        return pdir

    def load_metadata(self, name: str) -> ProfileMetadata:
        meta_file = self.paths.profile_meta_file(name)
        if meta_file.exists():
            try:
                raw = json.loads(meta_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return ProfileMetadata.from_dict(name, raw)
            except Exception:
                pass
        return ProfileMetadata(name=name)

    def save_metadata(self, meta: ProfileMetadata) -> None:
        self.create_dirs(meta.name)
        atomic_write_json(
            self.paths.profile_meta_file(meta.name),
            meta.to_dict(),
            restrict=True,
        )

    def update_metadata(self, name: str, **updates: Any) -> ProfileMetadata:
        meta = self.load_metadata(name)
        for key, value in updates.items():
            if hasattr(meta, key):
                setattr(meta, key, value)
        self.save_metadata(meta)
        return meta

    def get_disk_usage_bytes(self, name: str) -> int:
        pdir = self.paths.profile_dir(name)
        if not pdir.exists():
            return 0
        total = 0
        for item in pdir.rglob("*"):
            try:
                if item.is_file():
                    total += item.stat().st_size
            except OSError:
                pass
        return total
