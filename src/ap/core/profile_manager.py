"""High-level profile lifecycle management (CRUD, auth status, duplication)."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from ap.core.config_manager import ConfigManager
from ap.core.profile_store import ProfileMetadata, ProfileStore
from ap.core.token_manager import TokenManager
from ap.security.credential_store import CredentialStore
from ap.security.permissions import safe_rename, safe_rmtree
from ap.security.secrets import extract_email
from ap.utils.paths import AppPaths
from ap.utils.validation import validate_profile_name


class ProfileError(RuntimeError):
    """Base error for profile management operations."""


class ProfileNotFoundError(ProfileError):
    """Raised when a requested profile does not exist."""


class ProfileExistsError(ProfileError):
    """Raised when creating/renaming to an already-existing profile."""


@dataclass
class ProfileSummary:
    """Resolved view of a profile for CLI/TUI display."""

    name: str
    email: str | None
    authenticated: bool
    created_at: str
    last_used: str | None
    is_selected: bool
    disk_bytes: int
    home_dir: Path
    meta: ProfileMetadata


class ProfileManager:
    """Coordinates profile directories, metadata, and AP-scoped credentials."""

    def __init__(
        self,
        paths: AppPaths,
        store: ProfileStore,
        cred_store: CredentialStore,
        config_mgr: ConfigManager,
        token_mgr: TokenManager,
    ) -> None:
        self.paths = paths
        self.store = store
        self.cred_store = cred_store
        self.config_mgr = config_mgr
        self.token_mgr = token_mgr

    def list_profiles(self) -> list[ProfileSummary]:
        selected = self.config_mgr.get_selected_profile()
        summaries: list[ProfileSummary] = []
        for name in self.store.list_names():
            summaries.append(self.get_profile(name, selected_name=selected))
        return summaries

    def get_profile(self, name: str, selected_name: str | None = None) -> ProfileSummary:
        safe = validate_profile_name(name)
        if not self.store.exists(safe):
            raise ProfileNotFoundError(f"Profile '{safe}' does not exist.")
        if selected_name is None:
            selected_name = self.config_mgr.get_selected_profile()

        meta = self.store.load_metadata(safe)
        tok = self.cred_store.get_profile_token(safe)
        home_dir = self.paths.profile_home_dir(safe)
        has_local_tok = self.token_mgr.has_local_token_files(home_dir)
        authenticated = bool(tok) or has_local_tok

        email = meta.email
        if tok:
            extracted = extract_email(tok)
            if extracted and extracted != email:
                email = extracted
                meta = self.store.update_metadata(safe, email=email)
        elif not authenticated:
            email = None

        return ProfileSummary(
            name=safe,
            email=email,
            authenticated=authenticated,
            created_at=meta.created_at,
            last_used=meta.last_used,
            is_selected=(safe == selected_name),
            disk_bytes=self.store.get_disk_usage_bytes(safe),
            home_dir=home_dir,
            meta=meta,
        )

    def add_profile(self, name: str, notes: str | None = None) -> ProfileSummary:
        safe = validate_profile_name(name)
        if self.store.exists(safe):
            raise ProfileExistsError(f"Profile '{safe}' already exists.")
        self.paths.ensure_base_dirs()
        self.store.create_dirs(safe)
        meta = ProfileMetadata(
            name=safe,
            created_at=datetime.now(timezone.utc).isoformat(),
            notes=notes,
        )
        self.store.save_metadata(meta)
        return self.get_profile(safe)

    def rename_profile(self, old_name: str, new_name: str) -> ProfileSummary:
        old_safe = validate_profile_name(old_name)
        new_safe = validate_profile_name(new_name)
        if not self.store.exists(old_safe):
            raise ProfileNotFoundError(f"Profile '{old_safe}' does not exist.")
        if self.store.exists(new_safe):
            raise ProfileExistsError(f"Profile '{new_safe}' already exists.")

        old_dir = self.paths.profile_dir(old_safe)
        new_dir = self.paths.profile_dir(new_safe)
        safe_rename(old_dir, new_dir)

        meta = self.store.load_metadata(new_safe)
        meta.name = new_safe
        self.store.save_metadata(meta)

        if self.cred_store.is_available():
            self.cred_store.rename_profile_token(old_safe, new_safe)

        if self.config_mgr.get_selected_profile() == old_safe:
            self.config_mgr.set_selected_profile(new_safe)

        return self.get_profile(new_safe)

    def duplicate_profile(self, src_name: str, dst_name: str) -> tuple[ProfileSummary, int]:
        src_safe = validate_profile_name(src_name)
        dst_safe = validate_profile_name(dst_name)
        if not self.store.exists(src_safe):
            raise ProfileNotFoundError(f"Profile '{src_safe}' does not exist.")
        if self.store.exists(dst_safe):
            raise ProfileExistsError(f"Profile '{dst_safe}' already exists.")

        src_dir = self.paths.profile_dir(src_safe)
        dst_dir = self.paths.profile_dir(dst_safe)
        shutil.copytree(src_dir, dst_dir)

        stripped = self.token_mgr.strip_auth_files(self.paths.profile_home_dir(dst_safe))
        meta = ProfileMetadata(
            name=dst_safe,
            email=None,
            created_at=datetime.now(timezone.utc).isoformat(),
            last_used=None,
            quota=None,
        )
        self.store.save_metadata(meta)
        return self.get_profile(dst_safe), stripped

    def delete_profile(self, name: str) -> None:
        safe = validate_profile_name(name)
        if not self.store.exists(safe):
            raise ProfileNotFoundError(f"Profile '{safe}' does not exist.")
        target = self.paths.profile_dir(safe)
        safe_rmtree(target)
        if self.cred_store.is_available():
            self.cred_store.delete_profile_token(safe)
        if self.config_mgr.get_selected_profile() == safe:
            self.config_mgr.set_selected_profile(None)

    def reset_auth(self, name: str) -> int:
        safe = validate_profile_name(name)
        if not self.store.exists(safe):
            raise ProfileNotFoundError(f"Profile '{safe}' does not exist.")
        home_dir = self.paths.profile_home_dir(safe)
        cleared = self.token_mgr.strip_auth_files(home_dir)
        if self.cred_store.is_available() and self.cred_store.delete_profile_token(safe):
            cleared += 1
        self.store.update_metadata(safe, email=None, quota=None)
        return cleared
