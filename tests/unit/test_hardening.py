"""Hardening tests for Win32CredBridge, RecoveryManager, child PID, cleanup, force rollback, and browser shim."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests.conftest import make_token_json

from ap.core.container import AppContainer
from ap.core.recovery_manager import RecoveryError
from ap.security.credential_store import CredentialOperationError, _Win32CredBridge
from ap.security.locking import GlobalAuthLock


def test_win32_cred_bridge_blob_validation_and_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    valid_json = '{"id_token_email":"u@example.com","token":{"access_token":"x"}}'
    assert _Win32CredBridge._decode_valid_json(valid_json.encode("utf-8")) == valid_json
    assert _Win32CredBridge._decode_valid_json(valid_json.encode("utf-16-le")) == valid_json
    # Malformed / non-JSON / odd-length garbage must return None
    assert _Win32CredBridge._decode_valid_json(b"\xff\xfe\xfd") is None
    assert _Win32CredBridge._decode_valid_json(b"not-json") is None
    assert _Win32CredBridge._decode_valid_json(b"[1, 2, 3]") is None

    # Oversized credential must fail loudly
    oversized = json.dumps({"padding": "x" * 3000})
    with pytest.raises(CredentialOperationError, match="exceeds"):
        _Win32CredBridge.set_global_token(oversized)


def test_win32_cred_bridge_not_found_and_error_handling(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("Win32-only CredReadW/CredDeleteW test")

    class _CallableFn:
        def __init__(self, err: int) -> None:
            self._err = err
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            import ctypes

            ctypes.set_last_error(self._err)
            return 0

    class _FakeAdvapi:
        def __init__(self, last_err: int) -> None:
            self.CredReadW = _CallableFn(last_err)
            self.CredDeleteW = _CallableFn(last_err)
            self.CredFree = _CallableFn(0)

    # ERROR_NOT_FOUND (1168) -> None on read
    monkeypatch.setattr(_Win32CredBridge, "_load_advapi32", staticmethod(lambda: _FakeAdvapi(1168)))
    assert _Win32CredBridge.get_global_token() is None

    # Other Win32 error (e.g., ERROR_ACCESS_DENIED = 5) -> raises CredentialOperationError
    monkeypatch.setattr(_Win32CredBridge, "_load_advapi32", staticmethod(lambda: _FakeAdvapi(5)))
    with pytest.raises(CredentialOperationError, match="error 5"):
        _Win32CredBridge.get_global_token()
    assert _Win32CredBridge.delete_global_token() is False


def test_recovery_fails_when_expected_backup_missing(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    orig_global = make_token_json("orig@example.com")
    container.cred_store.set_global_agy_token(orig_global)

    container.recovery_mgr.begin_transaction("p1", "isolated")
    # Simulate missing backup
    container.cred_store.clear_tx_global_backup()

    with pytest.raises(RecoveryError, match="backup is missing"):
        container.recovery_mgr.commit_and_restore()

    # Transaction journal must still exist
    assert container.paths.active_tx_file.exists()


def test_recovery_fails_when_temp_global_delete_fails(
    container: AppContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.profile_mgr.add_profile("p1")
    # No previous global credential
    assert container.cred_store.get_global_agy_token() is None
    container.recovery_mgr.begin_transaction("p1", "login")
    container.cred_store.set_global_agy_token(make_token_json("temp@example.com"))

    monkeypatch.setattr(container.cred_store, "delete_global_agy_token", lambda: False)
    with pytest.raises(RecoveryError, match="Failed to remove temporary"):
        container.recovery_mgr.commit_and_restore()

    assert container.paths.active_tx_file.exists()


def test_recovery_skips_when_child_pid_still_alive(
    container: AppContainer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.profile_mgr.add_profile("p1")
    orig_global = make_token_json("orig@example.com")
    container.cred_store.set_global_agy_token(orig_global)

    container.recovery_mgr.begin_transaction("p1", "isolated")
    container.recovery_mgr.record_child_pid(424242)

    tx = container.recovery_mgr.read_active_transaction()
    assert tx is not None
    tx["parent_pid"] = 99999999  # dead parent
    tx["pid"] = 99999999
    container.paths.active_tx_file.write_text(json.dumps(tx), encoding="utf-8")

    # Simulate child_pid=424242 still alive, parent=99999999 dead
    monkeypatch.setattr(container.platform, "is_pid_running", lambda pid: pid == 424242)
    assert container.recovery_mgr.recover_if_interrupted() is None
    assert container.paths.active_tx_file.exists()

    # Now child dies -> recovery runs and restores global credential
    monkeypatch.setattr(container.platform, "is_pid_running", lambda pid: False)
    assert container.recovery_mgr.recover_if_interrupted() == "p1"
    assert not container.paths.active_tx_file.exists()
    assert container.cred_store.get_global_agy_token() == orig_global


def test_strip_auth_files_preserves_gemini_config_and_cache(container: AppContainer) -> None:
    p1 = container.profile_mgr.add_profile("p1")
    cfg_file = p1.home_dir / ".gemini" / "config" / "config.json"
    settings_file = p1.home_dir / ".gemini" / "antigravity-cli" / "settings.json"
    cache_file = p1.home_dir / ".gemini" / "antigravity-cli" / "cache" / "item.bin"
    auth_file = p1.home_dir / ".gemini" / "oauth_creds.json"
    slot_auth = p1.home_dir / ".agy_accounts" / "0" / ".gemini" / "google_accounts.json"

    for f in (cfg_file, settings_file, cache_file, auth_file, slot_auth):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("data", encoding="utf-8")

    removed = container.token_mgr.strip_auth_files(p1.home_dir)
    assert removed == 2
    assert not auth_file.exists()
    assert not slot_auth.exists()
    assert cfg_file.is_file()
    assert settings_file.is_file()
    assert cache_file.is_file()


def test_failed_forced_login_preserves_existing_profile_credential(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    orig_p1_tok = make_token_json("original@example.com", access_token="ya29.orig-p1")
    container.cred_store.set_profile_token("p1", orig_p1_tok)
    container.store.update_metadata("p1", email="original@example.com")

    # Simulate cancelled forced login (returns no token)
    monkeypatch.setattr(container.process_mgr, "run", lambda *a, **kw: 0)
    res = container.session_mgr.login_profile("p1", force=True)
    assert res.verified is False

    # Existing credential and email metadata must still be intact
    assert container.cred_store.get_profile_token("p1") == orig_p1_tok
    assert container.profile_mgr.get_profile("p1").email == "original@example.com"


def test_private_browser_shim_invocation_with_spaces(
    container: AppContainer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    browser_dir = tmp_path / "My Browser Dir"
    browser_dir.mkdir()
    out_file = tmp_path / "browser_called.json"

    browser_py = browser_dir / "fake_browser.py"
    browser_py.write_text(
        f"import json, sys\nopen({str(out_file)!r}, 'w', encoding='utf-8').write(json.dumps(sys.argv[1:]))\n",
        encoding="utf-8",
    )

    if os.name == "nt":
        fake_browser = browser_dir / "msedge.cmd"
        fake_browser.write_text(
            f'@echo off\r\n"{sys.executable}" "{browser_py}" %*\r\n',
            encoding="utf-8",
        )
        flag = "--inprivate"
    else:
        fake_browser = browser_dir / "msedge"
        fake_browser.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{browser_py}" "$@"\n',
            encoding="utf-8",
        )
        fake_browser.chmod(0o755)
        flag = "--inprivate"

    monkeypatch.setattr(container.platform, "find_private_browser_command", lambda: [str(fake_browser), flag])
    shim_dir = tmp_path / "shim_dir"
    shim = container.platform.create_private_browser_shim(shim_dir)
    assert shim is not None and shim.is_file()

    test_url = "https://accounts.google.com/o/oauth2/v2/auth?client_id=123"
    subprocess.run([str(shim), test_url], check=True, shell=False)
    args_received = json.loads(out_file.read_text(encoding="utf-8"))
    assert args_received == [flag, test_url]


def test_lock_released_on_recovery_error(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))
    container.cred_store.set_global_agy_token(make_token_json("orig@example.com"))

    monkeypatch.setattr(container.process_mgr, "run", lambda *a, **kw: 0)
    monkeypatch.setattr(
        container.recovery_mgr,
        "commit_and_restore",
        lambda: (_ for _ in ()).throw(RecoveryError("simulated restore failure")),
    )

    with pytest.raises(RecoveryError, match="simulated restore failure"):
        container.session_mgr.launch_profile("p1")

    lock = GlobalAuthLock(container.paths.auth_lock_file, profile_name="after")
    lock.acquire()
    lock.release()
