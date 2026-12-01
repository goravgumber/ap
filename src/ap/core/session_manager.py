"""Orchestrates profile switching and explicit OAuth login sessions safely."""

from __future__ import annotations

import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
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
from ap.security.secrets import extract_email, safe_merge_token
from ap.utils.logging import get_logger
from ap.utils.paths import AppPaths

_log = get_logger("session")

StepCallback = Callable[[str, str, str], None]


class AgyNotFoundError(FileNotFoundError):
    """Raised when the Antigravity CLI (`agy`) cannot be located."""


@dataclass
class LoginResult:
    """Structured outcome of `ap login <profile>`."""

    profile: str
    email: str | None
    verified: bool
    exit_code: int
    browser_isolated: bool
    error: str | None = None


class SessionManager:
    """Executes transactional `ap switch` and `ap login` sessions."""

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
        restore_err: Exception | None = None

        try:
            self.recovery_mgr.begin_transaction(summary.name, launch_mode)

            profile_tok = self.cred_store.get_profile_token(summary.name)
            if profile_tok:
                tok_email = extract_email(profile_tok)
                if summary.email and tok_email and tok_email != summary.email.lower():
                    raise RuntimeError(
                        f"Credential identity mismatch for '{summary.name}': "
                        f"token belongs to {tok_email}, expected {summary.email}."
                    )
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

            try:
                self.recovery_mgr.commit_and_restore()
            except Exception as exc:
                restore_err = exc
            finally:
                lock.release()

            if restore_err is not None:
                raise restore_err

    def login_profile(
        self,
        profile_name: str,
        expected_email: str | None = None,
        force: bool = False,
        cwd: Path | None = None,
        on_step: StepCallback | None = None,
    ) -> LoginResult:
        """Run an isolated OAuth sign-in flow and bind the verified account to `profile_name`."""

        def _step(step_id: str, status: str, detail: str = "") -> None:
            if on_step is not None:
                on_step(step_id, status, detail)

        self.recovery_mgr.recover_if_interrupted()
        summary = self.profile_mgr.get_profile(profile_name)
        agy_exe = self.resolve_agy()
        _step("validate", "done", f"Profile '{summary.name}' validated")

        work_dir = cwd or Path.cwd()
        profile_home = summary.home_dir
        profile_home.mkdir(parents=True, exist_ok=True)

        lock = GlobalAuthLock(self.paths.auth_lock_file, profile_name=summary.name)
        lock.acquire()
        _step("lock", "done", "Authentication lock acquired")

        temp_browser_dir = Path(tempfile.mkdtemp(prefix="ap_browser_"))
        restore_err: Exception | None = None
        browser_isolated = False

        try:
            if force:
                self.token_mgr.strip_auth_files(profile_home)
                self.cred_store.delete_profile_token(summary.name)
                self.store.update_metadata(summary.name, email=None, quota=None)
                bound_email = expected_email.strip().lower() if expected_email else None
            else:
                # Strip stale local token files so agy does not inherit an old local slot
                self.token_mgr.strip_auth_files(profile_home)
                bound_email = (
                    expected_email.strip().lower()
                    if expected_email
                    else (summary.email.lower() if summary.email else None)
                )

            self.recovery_mgr.begin_transaction(summary.name, "login")

            # Ensure the global agy slot is clean before starting OAuth
            deleted = self.cred_store.delete_global_agy_token()
            remaining = self.cred_store.get_global_agy_token()
            if not deleted or remaining is not None:
                return LoginResult(
                    profile=summary.name,
                    email=None,
                    verified=False,
                    exit_code=1,
                    browser_isolated=False,
                    error=(
                        "Could not clear the temporary global Antigravity credential slot "
                        "before starting sign-in. Aborting to prevent binding the wrong account."
                    ),
                )

            env = self.context.build_env(profile_home, mode="isolated")
            shim = self.platform.create_private_browser_shim(temp_browser_dir)
            if shim is not None:
                env["BROWSER"] = str(shim)
                browser_isolated = True

            _step("env", "done", "Profile environment prepared")
            _step("auth", "active", "Waiting for Google authentication in Antigravity")

            exit_code = self.process_mgr.run(
                executable=agy_exe,
                args=(),
                cwd=work_dir,
                env=env,
            )

            _step("verify", "active", "Verifying Google identity")
            captured_tok = self.cred_store.get_global_agy_token()
            if not captured_tok:
                return LoginResult(
                    profile=summary.name,
                    email=None,
                    verified=False,
                    exit_code=exit_code,
                    browser_isolated=browser_isolated,
                    error=(
                        "No credentials were captured during sign-in. "
                        "Authentication may have been cancelled."
                    ),
                )

            detected_email = extract_email(captured_tok)
            if not detected_email:
                return LoginResult(
                    profile=summary.name,
                    email=None,
                    verified=False,
                    exit_code=exit_code,
                    browser_isolated=browser_isolated,
                    error=(
                        "Credentials were returned, but the Google account email could not be "
                        "verified from the token."
                    ),
                )

            existing_tok = None if force else self.cred_store.get_profile_token(summary.name)
            merged_tok, final_email, status = safe_merge_token(
                captured_tok,
                existing_tok_str=existing_tok,
                bound_email=bound_email,
            )
            if not merged_tok or not final_email:
                return LoginResult(
                    profile=summary.name,
                    email=detected_email,
                    verified=False,
                    exit_code=exit_code,
                    browser_isolated=browser_isolated,
                    error=(
                        f"Account binding rejected ({status}). "
                        f"Run `ap reset-auth {summary.name}` if you want to switch this profile "
                        "to a different Google account."
                    ),
                )

            _step("save", "active", "Saving profile credentials")
            self.cred_store.set_profile_token(summary.name, merged_tok)
            persisted = self.cred_store.get_profile_token(summary.name)
            if not persisted or extract_email(persisted) != final_email:
                return LoginResult(
                    profile=summary.name,
                    email=final_email,
                    verified=False,
                    exit_code=exit_code,
                    browser_isolated=browser_isolated,
                    error="Credential persistence verification failed after writing to the OS store.",
                )

            self.store.update_metadata(
                summary.name,
                email=final_email,
                last_used=datetime.now(timezone.utc).isoformat(),
            )
            self.config_mgr.set_selected_profile(summary.name)
            _step("verify", "done", f"Verified {final_email}")
            _step("save", "done", "Credentials saved")

            return LoginResult(
                profile=summary.name,
                email=final_email,
                verified=True,
                exit_code=exit_code,
                browser_isolated=browser_isolated,
            )
        finally:
            shutil.rmtree(temp_browser_dir, ignore_errors=True)
            try:
                self.recovery_mgr.commit_and_restore()
            except Exception as exc:
                restore_err = exc
            finally:
                lock.release()

            if restore_err is not None:
                raise restore_err
