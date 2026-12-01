"""Windows-specific platform, path, credential store, and file locking tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from tests.conftest import UnavailableKeyringBackend

from ap.platforms.windows import WindowsAdapter
from ap.security.credential_store import CredentialStore, CredentialStoreUnavailableError
from ap.security.permissions import safe_rmtree


def test_windows_adapter_isolated_env(tmp_path: Path) -> None:
    adapter = WindowsAdapter()
    home = tmp_path / "profiles" / "p1" / "home"
    env = adapter.build_isolated_env({"PATH": "C:\\Windows\\System32"}, home)

    assert env["USERPROFILE"] == str(home)
    assert env["HOME"] == str(home)
    assert env["APPDATA"] == str(home / "AppData" / "Roaming")
    assert env["LOCALAPPDATA"] == str(home / "AppData" / "Local")
    assert (home / "AppData" / "Roaming").is_dir()
    assert (home / "AppData" / "Local").is_dir()


def test_windows_adapter_resolve_agy_via_env_var(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_agy = tmp_path / "agy.exe"
    fake_agy.write_text("dummy", encoding="utf-8")
    monkeypatch.setenv("AP_AGY_PATH", str(fake_agy))

    adapter = WindowsAdapter()
    resolved = adapter.resolve_agy_executable()
    assert resolved == fake_agy


def test_windows_pid_liveness_check() -> None:
    if os.name != "nt":
        pytest.skip("Windows-only PID check")
    adapter = WindowsAdapter()
    assert adapter.is_pid_running(os.getpid()) is True
    assert adapter.is_pid_running(99999999) is False


def test_unavailable_credential_store_fails_loudly() -> None:
    store = CredentialStore(backend=UnavailableKeyringBackend())
    with pytest.raises(RuntimeError):
        store.set_profile_token("p1", "{}")

    # Real FailKeyring simulation via monkeypatch
    class _FailKeyring:
        pass

    store2 = CredentialStore()
    store2._backend = None
    import keyring

    orig = keyring.get_keyring
    try:
        keyring.get_keyring = lambda: _FailKeyring()  # type: ignore[assignment]
        with pytest.raises(CredentialStoreUnavailableError):
            store2._get_backend()
    finally:
        keyring.get_keyring = orig


def test_safe_rmtree_removes_tree(tmp_path: Path) -> None:
    target = tmp_path / "to_delete"
    (target / "nested").mkdir(parents=True)
    (target / "nested" / "file.txt").write_text("ok", encoding="utf-8")
    safe_rmtree(target)
    assert not target.exists()
