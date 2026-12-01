"""Transaction journal and crash-recovery manager for global auth swaps."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from ap.core.profile_store import ProfileStore
from ap.core.token_manager import TokenManager
from ap.platforms.base import PlatformAdapter
from ap.security.credential_store import CredentialStore
from ap.security.locking import GlobalAuthLock, LockAcquisitionError
from ap.security.permissions import atomic_write_json
from ap.utils.logging import get_logger
from ap.utils.paths import AppPaths

_log = get_logger("recovery")


class RecoveryError(RuntimeError):
    """Raised when global credential restoration or verification fails."""


class RecoveryManager:
    """Tracks active global keyring transactions and restores state after crashes."""

    def __init__(
        self,
        paths: AppPaths,
        cred_store: CredentialStore,
        store: ProfileStore,
        token_mgr: TokenManager,
        platform: PlatformAdapter,
    ) -> None:
        self.paths = paths
        self.cred_store = cred_store
        self.store = store
        self.token_mgr = token_mgr
        self.platform = platform

    def read_active_transaction(self) -> dict[str, Any] | None:
        if not self.paths.active_tx_file.exists():
            return None
        try:
            data = json.loads(self.paths.active_tx_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def begin_transaction(self, profile_name: str, mode: str) -> None:
        """Snapshot the current global `agy` credential into OS keyring backup and write tx journal."""
        self.paths.ensure_base_dirs()
        prev_global = self.cred_store.get_global_agy_token()
        if prev_global:
            self.cred_store.save_tx_global_backup(prev_global)
        else:
            self.cred_store.clear_tx_global_backup()

        pid = os.getpid()
        tx = {
            "profile": profile_name,
            "mode": mode,
            "pid": pid,
            "parent_pid": pid,
            "child_pid": None,
            "had_previous_global": bool(prev_global),
            "started_at": time.time(),
        }
        atomic_write_json(self.paths.active_tx_file, tx, restrict=True)

    def record_child_pid(self, child_pid: int) -> None:
        """Persist the spawned Antigravity child PID into `active_tx.json`."""
        tx = self.read_active_transaction()
        if tx is None:
            return
        tx["child_pid"] = child_pid
        atomic_write_json(self.paths.active_tx_file, tx, restrict=True)

    def commit_and_restore(self) -> None:
        """Restore the pre-session global `agy` credential and verify before clearing journal.

        Never clears `backup:previous_global` or `active_tx.json` if restoration or
        verification fails.
        """
        tx = self.read_active_transaction()
        if tx is None:
            return

        if tx.get("had_previous_global"):
            prev = self.cred_store.get_tx_global_backup()
            if not prev:
                _log.error("Transaction backup missing for expected previous global credential.")
                raise RecoveryError(
                    "Expected previous global credential backup is missing. "
                    "Transaction journal preserved for manual inspection."
                )
            try:
                self.cred_store.set_global_agy_token(prev)
                read_back = self.cred_store.get_global_agy_token()
                if read_back != prev:
                    raise RecoveryError("Read-back verification failed after restoring global credential.")
            except RecoveryError:
                raise
            except Exception as exc:
                _log.error("Failed to restore previous global credential: %s", exc)
                raise RecoveryError(
                    "Failed to restore your previous global Antigravity credential. "
                    "Transaction backup and journal were preserved for automatic recovery."
                ) from exc
        else:
            deleted = self.cred_store.delete_global_agy_token()
            remaining = self.cred_store.get_global_agy_token()
            if not deleted or remaining is not None:
                _log.error("Failed to delete temporary global Antigravity credential.")
                raise RecoveryError(
                    "Failed to remove temporary global Antigravity credential. "
                    "Transaction journal preserved for automatic recovery."
                )

        self.cred_store.clear_tx_global_backup()
        self.paths.active_tx_file.unlink(missing_ok=True)

    def recover_if_interrupted(self) -> str | None:
        """Recover from an interrupted session only if both parent and child PIDs are dead.

        Returns the recovered profile name if recovery ran, else None.
        """
        tx = self.read_active_transaction()
        if not tx:
            return None

        parent_pid = int(tx.get("parent_pid") or tx.get("pid") or 0)
        child_pid = int(tx.get("child_pid") or 0)

        if parent_pid and self.platform.is_pid_running(parent_pid):
            return None
        if child_pid and self.platform.is_pid_running(child_pid):
            return None

        lock = GlobalAuthLock(self.paths.auth_lock_file, profile_name="recovery")
        try:
            lock.acquire()
        except LockAcquisitionError:
            return None

        try:
            tx = self.read_active_transaction()
            if not tx:
                return None

            parent_pid = int(tx.get("parent_pid") or tx.get("pid") or 0)
            child_pid = int(tx.get("child_pid") or 0)
            if (parent_pid and self.platform.is_pid_running(parent_pid)) or (
                child_pid and self.platform.is_pid_running(child_pid)
            ):
                return None

            profile_name = tx.get("profile")
            if isinstance(profile_name, str) and self.store.exists(profile_name):
                meta = self.store.load_metadata(profile_name)
                has_profile_cred = bool(self.cred_store.get_profile_token(profile_name))
                if has_profile_cred or meta.email:
                    try:
                        self.token_mgr.sync_global_keyring_to_profile(profile_name)
                    except Exception as exc:
                        _log.warning("Recovery sync failed for '%s': %s", profile_name, exc)

            self.commit_and_restore()
            _log.info("Recovered interrupted transaction for profile '%s'.", profile_name)
            return profile_name if isinstance(profile_name, str) else None
        finally:
            lock.release()
