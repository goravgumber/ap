"""Comprehensive authentication, login, isolation, and failure-injection tests."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from tests.conftest import MemoryKeyringBackend, make_token_json
from typer.testing import CliRunner

from ap.cli import app
from ap.core.container import AppContainer, build_container
from ap.core.recovery_manager import RecoveryError
from ap.security.locking import GlobalAuthLock, LockAcquisitionError
from ap.security.secrets import extract_email


def _make_fake_login_process(
    container: AppContainer,
    token_to_write: str | None = None,
    raise_exc: Exception | None = None,
    exit_code: int = 0,
):
    """Return a fake `process_mgr.run` that simulates `agy` OAuth or session behavior."""

    def _fake_run(executable, args, cwd, env, on_spawn=None):
        # Verify global slot was cleared before fresh login
        if raise_exc is not None:
            raise raise_exc
        if token_to_write is not None:
            container.cred_store.set_global_agy_token(token_to_write)
        return exit_code

    return _fake_run


def test_two_profiles_login_independently_and_survive_restart(
    tmp_path: Path,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "ap_data"
    mem_kr = MemoryKeyringBackend()
    orig_global = make_token_json("default@example.com", access_token="ya29.default")
    mem_kr.set_password("gemini", "antigravity", orig_global)

    c1 = build_container(data_dir=data_dir, keyring_backend=mem_kr)
    c1.config_mgr.set("agy_path", str(mock_agy_exe))
    c1.profile_mgr.add_profile("p1")
    c1.profile_mgr.add_profile("p2")

    tok1 = make_token_json("account1@example.com", access_token="ya29.acct1", refresh_token="1//rt1")
    tok2 = make_token_json("account2@example.com", access_token="ya29.acct2", refresh_token="1//rt2")

    # 1. Login p1
    monkeypatch.setattr(c1.process_mgr, "run", _make_fake_login_process(c1, token_to_write=tok1))
    res1 = c1.session_mgr.login_profile("p1")
    assert res1.verified is True
    assert res1.email == "account1@example.com"
    # Global credential restored after p1 login
    assert c1.cred_store.get_global_agy_token() == orig_global

    # 2. Login p2
    monkeypatch.setattr(c1.process_mgr, "run", _make_fake_login_process(c1, token_to_write=tok2))
    res2 = c1.session_mgr.login_profile("p2")
    assert res2.verified is True
    assert res2.email == "account2@example.com"
    assert c1.cred_store.get_global_agy_token() == orig_global

    # 3. Simulate fresh application restart
    c2 = build_container(data_dir=data_dir, keyring_backend=mem_kr)
    c2.config_mgr.set("agy_path", str(mock_agy_exe))
    assert c2.profile_mgr.get_profile("p1").email == "account1@example.com"
    assert c2.profile_mgr.get_profile("p2").email == "account2@example.com"

    # 4. Switch to p1 and p2 and verify each injects its own credential into global slot
    seen_emails: list[str | None] = []

    def _capture_switch(executable, args, cwd, env, on_spawn=None):
        seen_emails.append(extract_email(c2.cred_store.get_global_agy_token()))
        return 0

    monkeypatch.setattr(c2.process_mgr, "run", _capture_switch)
    assert c2.session_mgr.launch_profile("p1") == 0
    assert c2.session_mgr.launch_profile("p2") == 0
    assert seen_emails == ["account1@example.com", "account2@example.com"]
    assert c2.cred_store.get_global_agy_token() == orig_global


def test_login_cancelled_no_credentials_returned(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    orig_global = make_token_json("orig@example.com")
    container.cred_store.set_global_agy_token(orig_global)

    monkeypatch.setattr(container.process_mgr, "run", _make_fake_login_process(container, token_to_write=None))
    res = container.session_mgr.login_profile("p1")
    assert res.verified is False
    assert "cancelled" in (res.error or "").lower() or "no credentials" in (res.error or "").lower()
    assert container.cred_store.get_profile_token("p1") is None
    assert container.cred_store.get_global_agy_token() == orig_global


def test_login_rejects_unidentifiable_email(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    no_email_tok = json.dumps({"token": {"access_token": "ya29.noemail"}})

    monkeypatch.setattr(container.process_mgr, "run", _make_fake_login_process(container, token_to_write=no_email_tok))
    res = container.session_mgr.login_profile("p1")
    assert res.verified is False
    assert "email" in (res.error or "").lower()
    assert container.cred_store.get_profile_token("p1") is None


def test_login_rejects_wrong_google_account(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p2")
    wrong_tok = make_token_json("account1@example.com")

    monkeypatch.setattr(container.process_mgr, "run", _make_fake_login_process(container, token_to_write=wrong_tok))
    res = container.session_mgr.login_profile("p2", expected_email="account2@example.com")
    assert res.verified is False
    assert "mismatch" in (res.error or "").lower()
    assert container.cred_store.get_profile_token("p2") is None


def test_login_succeeds_even_if_no_private_browser_found(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    monkeypatch.setattr(container.platform, "find_private_browser_command", lambda: None)
    monkeypatch.setattr(
        container.process_mgr,
        "run",
        _make_fake_login_process(container, token_to_write=make_token_json("acct1@example.com")),
    )
    res = container.session_mgr.login_profile("p1")
    assert res.verified is True
    assert res.browser_isolated is False


def test_login_detects_credential_store_write_failure(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    monkeypatch.setattr(
        container.process_mgr,
        "run",
        _make_fake_login_process(container, token_to_write=make_token_json("acct1@example.com")),
    )
    monkeypatch.setattr(container.cred_store, "get_profile_token", lambda name: None)
    res = container.session_mgr.login_profile("p1")
    assert res.verified is False
    assert "persistence verification failed" in (res.error or "").lower()


def test_switch_restores_global_even_on_process_exception(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    orig_global = make_token_json("orig@example.com")
    container.cred_store.set_global_agy_token(orig_global)
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))

    monkeypatch.setattr(
        container.process_mgr,
        "run",
        _make_fake_login_process(container, raise_exc=RuntimeError("boom")),
    )
    with pytest.raises(RuntimeError, match="boom"):
        container.session_mgr.launch_profile("p1")

    assert container.cred_store.get_global_agy_token() == orig_global
    assert not container.paths.active_tx_file.exists()


def test_restore_failure_preserves_backup_and_releases_lock(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    orig_global = make_token_json("orig@example.com")
    container.cred_store.set_global_agy_token(orig_global)
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))

    # Allow first set_global_agy_token (loading p1), fail on restore
    orig_set = container.cred_store.set_global_agy_token
    calls = {"count": 0}

    def _flaky_set(tok: str) -> None:
        calls["count"] += 1
        if calls["count"] >= 2:
            raise OSError("keyring write failed during restore")
        orig_set(tok)

    monkeypatch.setattr(container.cred_store, "set_global_agy_token", _flaky_set)
    monkeypatch.setattr(container.process_mgr, "run", _make_fake_login_process(container))

    with pytest.raises(RecoveryError):
        container.session_mgr.launch_profile("p1")

    # Backup and tx journal must remain intact for recovery, AND lock must be released
    assert container.paths.active_tx_file.exists()
    assert container.cred_store.get_tx_global_backup() == orig_global
    lock = GlobalAuthLock(container.paths.auth_lock_file, profile_name="check")
    lock.acquire()
    lock.release()

    # Now restore works on next invocation recovery
    monkeypatch.setattr(container.cred_store, "set_global_agy_token", orig_set)
    tx = container.recovery_mgr.read_active_transaction()
    assert tx is not None
    tx["pid"] = 99999999
    tx["parent_pid"] = 99999999
    container.paths.active_tx_file.write_text(json.dumps(tx), encoding="utf-8")

    recovered = container.recovery_mgr.recover_if_interrupted()
    assert recovered == "p1"
    assert container.cred_store.get_global_agy_token() == orig_global
    assert not container.paths.active_tx_file.exists()


def test_concurrent_login_prevented(
    container: AppContainer,
    mock_agy_exe: Path,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    lock = GlobalAuthLock(container.paths.auth_lock_file, profile_name="other")
    lock.acquire()
    try:
        with pytest.raises(LockAcquisitionError):
            container.session_mgr.login_profile("p1")
    finally:
        lock.release()


def test_token_refresh_during_switch_does_not_affect_p2(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    container.profile_mgr.add_profile("p1")
    container.profile_mgr.add_profile("p2")

    p1_orig = make_token_json("p1@example.com", access_token="ya29.p1.old", refresh_token="1//rt1")
    p2_orig = make_token_json("p2@example.com", access_token="ya29.p2.old", refresh_token="1//rt2")
    p1_refreshed = make_token_json("p1@example.com", access_token="ya29.p1.new", refresh_token="1//rt1")

    container.cred_store.set_profile_token("p1", p1_orig)
    container.cred_store.set_profile_token("p2", p2_orig)

    monkeypatch.setattr(container.process_mgr, "run", _make_fake_login_process(container, token_to_write=p1_refreshed))
    container.session_mgr.launch_profile("p1")

    assert json.loads(container.cred_store.get_profile_token("p1") or "{}")["token"]["access_token"] == "ya29.p1.new"
    assert container.cred_store.get_profile_token("p2") == p2_orig


def test_cli_login_and_list_ux(
    tmp_path: Path,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "cli_data"))
    mem_kr = MemoryKeyringBackend()
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._get_backend", lambda self: mem_kr)
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._use_win32_global_bridge", lambda self: False)

    runner = CliRunner()
    assert runner.invoke(app, ["add", "p1"]).exit_code == 0
    assert runner.invoke(app, ["config", "set", "agy-path", str(mock_agy_exe)]).exit_code == 0

    tok1 = make_token_json("acct1@example.com")
    monkeypatch.setattr(
        "ap.core.process_manager.ProcessManager.run",
        lambda self, executable, args, cwd, env, on_spawn=None: (
            mem_kr.set_password("gemini", "antigravity", tok1) or 0
        ),
    )

    res_login = runner.invoke(app, ["login", "p1"])
    assert res_login.exit_code == 0
    assert "Account binding complete" in res_login.stdout
    assert "acct1@example.com" in res_login.stdout

    res_list = runner.invoke(app, ["list"])
    assert res_list.exit_code == 0
    assert "Connected" in res_list.stdout
    assert "acct1@example.com" in res_list.stdout

    # Also verify non-interactive `ap add` without name gives clear error
    res_add_no_name = runner.invoke(app, ["add"])
    assert res_add_no_name.exit_code == 1
    assert "Profile name is required" in res_add_no_name.stdout


@pytest.mark.skipif(os.name != "nt", reason="Windows CredBridge path check")
def test_win32_cred_bridge_is_used_when_no_mock_backend() -> None:
    from ap.security.credential_store import CredentialStore

    cs = CredentialStore()
    assert cs._use_win32_global_bridge() is True
