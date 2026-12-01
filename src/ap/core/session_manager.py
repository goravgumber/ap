"""Orchestrates switching to a profile and running an Antigravity session safely."""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from ap.core.config_manager import ConfigManager
from ap.core.process_manager import ProcessManager
from ap.core.profile_context import ProfileContext
from ap.core.profile_manager import ProfileManager
from ap.core.profile_store import ProfileStore
from ap.core.recovery_manager import RecoveryManager
from ap.core.token_manager import TokenManager
from ap.platforms.base import PlatformAdapter
from ap.security.credential_store import CredentialStore
from ap.security.locking import GlobalAuthLock
from ap.utils.logging import get_logger
from ap.utils.paths import AppPaths

_log = get_logger("session")


class AgyNotFoundError(FileNotFoundError):
    """Raised when the Antigravity CLI (`agy`) cannot be located."""


class SessionManager:
    """Executes transactional `ap switch <profile>` sessions."""

    def __init__(
        self,
        paths: AppPaths,
        platform: PlatformAdapter,
        config_mgr: ConfigManager,
        store: ProfileStore,
        profile_mgr: ProfileManager,
        cred_store: CredentialStore,
        token_mgr: TokenManager,
        recovery_mgr: RecoveryManager,
        context: ProfileContext,
        process_mgr: ProcessManager,
    ) -> None:
        self.paths = paths
        self.platform = platform
        self.config_mgr = config_mgr
        self.store = store
        self.profile_mgr = profile_mgr
        self.cred_store = cred_store
        self.token_mgr = token_mgr
        self.recovery_mgr = recovery_mgr
        self.context = context
        self.process_mgr = process_mgr

    def resolve_agy(self) -> Path:
        custom = self.config_mgr.get("agy_path")
        exe = self.platform.resolve_agy_executable(custom_path=custom)
        if not exe:
            raise AgyNotFoundError(
                "Could not find Antigravity CLI ('agy'). "
                "Install Antigravity, add it to PATH, or set `ap config set agy-path <path>` "
                "or `AP_AGY_PATH`."
            )
        return exe

    def launch_profile(
        self,
        profile_name: str,
        args: Sequence[str] = (),
        mode: str | None = None,
        cwd: Path | None = None,
    ) -> int:
        """Switch to `profile_name`, launch `agy`, and safely restore global state on exit."""
        self.recovery_mgr.recover_if_interrupted()
        summary = self.profile_mgr.get_profile(profile_name)
        agy_exe = self.resolve_agy()

        cfg = self.config_mgr.load_config()
        launch_mode = mode or cfg.get("default_mode", "isolated")
        sync_interval = float(cfg.get("auto_sync_interval", 3.0))
        work_dir = cwd or Path.cwd()
        profile_home = summary.home_dir
        profile_home.mkdir(parents=True, exist_ok=True)

        lock = GlobalAuthLock(self.paths.auth_lock_file, profile_name=summary.name)
        lock.acquire()

        session_start_ts = time.time()
        stop_event = threading.Event()
        watcher: threading.Thread | None = None
        stale_token: str | None = None

        try:
            self.recovery_mgr.begin_transaction(summary.name, launch_mode)

            profile_tok = self.cred_store.get_profile_token(summary.name)
            if profile_tok:
                self.cred_store.set_global_agy_token(profile_tok)
            else:
                self.cred_store.delete_global_agy_token()
                stale_token = self.cred_store.get_global_agy_token()

            if launch_mode == "unified":
                self.context.swap_in_unified(profile_home)
            else:
                self.token_mgr.preseed_agy_slots(profile_home)

            env = self.context.build_env(profile_home, mode=launch_mode)
            self.config_mgr.set_selected_profile(summary.name)
            self.store.update_metadata(
                summary.name,
                last_used=datetime.now(timezone.utc).isoformat(),
            )

            def _sync_loop() -> None:
                while not stop_event.is_set():
                    try:
                        self.token_mgr.sync_global_keyring_to_profile(
                            summary.name,
                            stale_token=stale_token,
                        )
                    except Exception as exc:
                        _log.debug("Background sync error: %s", exc)
                    stop_event.wait(sync_interval)

            watcher = threading.Thread(
                target=_sync_loop,
                name=f"ap-sync-{summary.name}",
                daemon=True,
            )
            watcher.start()

            return self.process_mgr.run(
                executable=agy_exe,
                args=args,
                cwd=work_dir,
                env=env,
            )
        finally:
            stop_event.set()
            if watcher is not None:
                watcher.join(timeout=2.0)

            try:
                self.token_mgr.sync_global_keyring_to_profile(
                    summary.name,
                    stale_token=stale_token,
                )
            except Exception as exc:
                _log.warning("Final token sync failed for '%s': %s", summary.name, exc)

            if launch_mode == "unified":
                try:
                    self.context.save_back_unified(profile_home)
                except Exception as exc:
                    _log.warning("Unified save-back failed for '%s': %s", summary.name, exc)
            else:
                self.token_mgr.harvest_newest_token_files(profile_home, session_start_ts)

            self.store.update_metadata(
                summary.name,
                last_used=datetime.now(timezone.utc).isoformat(),
            )
            self.recovery_mgr.commit_and_restore()
            lock.release()
