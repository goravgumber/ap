"""Platform-aware application directory layout."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

from ap.utils.validation import ensure_within_directory, validate_profile_name


@dataclass(frozen=True)
class AppPaths:
    """Resolved directories and key files for AP."""

    data_dir: Path
    real_home: Path

    @property
    def config_dir(self) -> Path:
        return self.data_dir / "config"

    @property
    def config_file(self) -> Path:
        return self.config_dir / "config.json"

    @property
    def state_file(self) -> Path:
        return self.config_dir / "state.json"

    @property
    def profiles_dir(self) -> Path:
        return self.data_dir / "profiles"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def log_file(self) -> Path:
        return self.logs_dir / "ap.log"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def transactions_dir(self) -> Path:
        return self.data_dir / "transactions"

    @property
    def active_tx_file(self) -> Path:
        return self.transactions_dir / "active_tx.json"

    @property
    def locks_dir(self) -> Path:
        return self.data_dir / "locks"

    @property
    def auth_lock_file(self) -> Path:
        return self.locks_dir / "auth.lock"

    @property
    def legacy_agyp_dir(self) -> Path:
        return self.real_home / "agyp-profiles"

    def profile_dir(self, name: str) -> Path:
        safe_name = validate_profile_name(name)
        return ensure_within_directory(self.profiles_dir, self.profiles_dir / safe_name)

    def profile_meta_file(self, name: str) -> Path:
        return self.profile_dir(name) / "profile.json"

    def profile_home_dir(self, name: str) -> Path:
        return self.profile_dir(name) / "home"

    def ensure_base_dirs(self) -> None:
        for d in (
            self.data_dir,
            self.config_dir,
            self.profiles_dir,
            self.cache_dir,
            self.logs_dir,
            self.backups_dir,
            self.transactions_dir,
            self.locks_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


def get_real_home() -> Path:
    """Resolve the user's real OS home directory."""
    if os.name == "nt":
        up = os.environ.get("USERPROFILE")
        if up:
            return Path(up)
        return Path.home()
    try:
        import pwd

        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, AttributeError):
        return Path.home()


def get_app_paths(data_dir_override: Path | None = None) -> AppPaths:
    """Build `AppPaths`, honoring `AP_DATA_DIR` for overrides and tests."""
    if data_dir_override is not None:
        data_dir = Path(data_dir_override)
    else:
        env_override = os.environ.get("AP_DATA_DIR")
        if env_override:
            data_dir = Path(env_override)
        else:
            data_dir = Path(user_data_dir("ap", appauthor=False))
    return AppPaths(data_dir=data_dir, real_home=get_real_home())
