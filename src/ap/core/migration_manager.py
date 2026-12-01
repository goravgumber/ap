"""Non-destructive migration from legacy AGYP (`~/agyp-profiles/`) to AP."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ap.core.profile_store import ProfileMetadata, ProfileStore
from ap.security.credential_store import CredentialStore
from ap.security.secrets import extract_email
from ap.utils.paths import AppPaths
from ap.utils.validation import ValidationError, validate_profile_name


@dataclass
class MigrationItem:
    """Preview/result of migrating a single legacy AGYP profile."""

    name: str
    legacy_dir: Path
    email: str | None
    has_keyring_token: bool
    destination_exists: bool
    status: str  # ready | skip_exists | invalid_name | migrated | skipped


class MigrationManager:
    """Inspects `~/agyp-profiles/` and migrates profiles non-destructively into AP."""

    def __init__(
        self,
        paths: AppPaths,
        store: ProfileStore,
        cred_store: CredentialStore,
    ) -> None:
        self.paths = paths
        self.store = store
        self.cred_store = cred_store

    def has_legacy_profiles(self) -> bool:
        legacy = self.paths.legacy_agyp_dir
        if not legacy.is_dir():
            return False
        return any(d.is_dir() and not d.name.startswith(".") for d in legacy.iterdir())

    def plan(self) -> list[MigrationItem]:
        legacy = self.paths.legacy_agyp_dir
        if not legacy.is_dir():
            return []

        items: list[MigrationItem] = []
        meta_dir = legacy / ".meta"

        for entry in sorted(legacy.iterdir(), key=lambda p: p.name):
            if not entry.is_dir() or entry.name.startswith("."):
                continue

            try:
                safe_name = validate_profile_name(entry.name)
            except ValidationError:
                items.append(
                    MigrationItem(
                        name=entry.name,
                        legacy_dir=entry,
                        email=None,
                        has_keyring_token=False,
                        destination_exists=False,
                        status="invalid_name",
                    )
                )
                continue

            tok_str = self._read_legacy_token(entry)
            email = extract_email(tok_str) if tok_str else None
            if not email:
                meta_file = meta_dir / f"{entry.name}.json"
                if meta_file.exists():
                    try:
                        raw = json.loads(meta_file.read_text(encoding="utf-8"))
                        email = raw.get("email")
                    except Exception:
                        pass

            dest_exists = self.store.exists(safe_name)
            items.append(
                MigrationItem(
                    name=safe_name,
                    legacy_dir=entry,
                    email=email,
                    has_keyring_token=bool(tok_str),
                    destination_exists=dest_exists,
                    status="skip_exists" if dest_exists else "ready",
                )
            )
        return items

    def execute(self, overwrite: bool = False) -> list[MigrationItem]:
        """Copy legacy AGYP profiles into AP and import tokens into OS CredentialStore.

        Never deletes or modifies `~/agyp-profiles/`.
        """
        self.paths.ensure_base_dirs()
        planned = self.plan()
        results: list[MigrationItem] = []
        meta_dir = self.paths.legacy_agyp_dir / ".meta"

        for item in planned:
            if item.status == "invalid_name":
                results.append(item)
                continue
            if item.destination_exists and not overwrite:
                item.status = "skipped"
                results.append(item)
                continue

            self.store.create_dirs(item.name)
            dst_home = self.paths.profile_home_dir(item.name)

            # Copy .gemini and .agy_accounts non-destructively (excluding plaintext keyring backups)
            for sub_name in (".gemini", ".agy_accounts"):
                src_sub = item.legacy_dir / sub_name
                if src_sub.is_dir():
                    shutil.copytree(src_sub, dst_home / sub_name, dirs_exist_ok=True)

            # Import legacy plaintext keyring_token.json into OS CredentialStore
            tok_str = self._read_legacy_token(item.legacy_dir)
            if tok_str:
                self.cred_store.set_profile_token(item.name, tok_str)

            # Migrate metadata
            legacy_meta: dict = {}
            meta_file = meta_dir / f"{item.legacy_dir.name}.json"
            if meta_file.exists():
                try:
                    legacy_meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except Exception:
                    pass

            meta = ProfileMetadata(
                name=item.name,
                email=item.email or legacy_meta.get("email"),
                created_at=legacy_meta.get("created_at") or datetime.now(timezone.utc).isoformat(),
                last_used=legacy_meta.get("last_used"),
            )
            self.store.save_metadata(meta)

            item.status = "migrated"
            results.append(item)

        return results

    @staticmethod
    def _read_legacy_token(legacy_profile_dir: Path) -> str | None:
        for fname in ("keyring_token.json", "keyring_token.json.bak"):
            p = legacy_profile_dir / fname
            if p.is_file() and p.stat().st_size > 10:
                try:
                    return p.read_text(encoding="utf-8").strip()
                except OSError:
                    pass
        return None
