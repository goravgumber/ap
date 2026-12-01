"""Integration tests for profile switching, argument forwarding, cwd preservation, and CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from tests.conftest import MemoryKeyringBackend, make_token_json
from typer.testing import CliRunner

from ap.cli import app
from ap.core.container import AppContainer
from ap.security.locking import GlobalAuthLock, LockAcquisitionError


def test_switch_isolates_env_preserves_cwd_forwards_args_and_restores_global(
    container: AppContainer,
    mock_agy_exe: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.profile_mgr.add_profile("p1")
    container.profile_mgr.add_profile("p2")
    p1_tok = make_token_json("p1@gmail.com", access_token="ya29.p1")
    p2_tok = make_token_json("p2@gmail.com", access_token="ya29.p2")
    orig_global = make_token_json("orig@gmail.com", access_token="ya29.orig")

    container.cred_store.set_profile_token("p1", p1_tok)
    container.cred_store.set_profile_token("p2", p2_tok)
    container.cred_store.set_global_agy_token(orig_global)
    container.config_mgr.set("agy_path", str(mock_agy_exe))

    work_dir = tmp_path / "my_project"
    work_dir.mkdir()
    out_file = tmp_path / "agy_out.json"
    monkeypatch.setenv("AP_TEST_OUTPUT", str(out_file))

    special_args = ["--model", "gemini-3.8-flash-high", "-p", "hello 'world' \"quoted\" café"]
    exit_code = container.session_mgr.launch_profile("p2", args=special_args, cwd=work_dir)
    assert exit_code == 0

    captured = json.loads(out_file.read_text(encoding="utf-8"))
    assert Path(captured["cwd"]).resolve() == work_dir.resolve()
    assert captured["argv"] == special_args

    p2_home = container.paths.profile_home_dir("p2")
    assert Path(captured["HOME"]).resolve() == p2_home.resolve()
    if os.name == "nt":
        assert Path(captured["USERPROFILE"]).resolve() == p2_home.resolve()
        assert Path(captured["APPDATA"]).resolve() == (p2_home / "AppData" / "Roaming").resolve()
        assert Path(captured["LOCALAPPDATA"]).resolve() == (p2_home / "AppData" / "Local").resolve()
    else:
        assert Path(captured["XDG_CONFIG_HOME"]).resolve() == (p2_home / ".config").resolve()

    # Global credential must be restored after session exits
    assert container.cred_store.get_global_agy_token() == orig_global
    assert container.config_mgr.get_selected_profile() == "p2"


def test_switch_propagates_nonzero_exit_code(
    container: AppContainer,
    mock_agy_exe: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container.profile_mgr.add_profile("p1")
    container.config_mgr.set("agy_path", str(mock_agy_exe))
    monkeypatch.setenv("AP_TEST_EXIT_CODE", "42")

    code = container.session_mgr.launch_profile("p1")
    assert code == 42


def test_switch_refuses_concurrent_session_when_locked(
    container: AppContainer,
    mock_agy_exe: Path,
) -> None:
    container.profile_mgr.add_profile("p1")
    container.profile_mgr.add_profile("p2")
    container.config_mgr.set("agy_path", str(mock_agy_exe))

    lock = GlobalAuthLock(container.paths.auth_lock_file, profile_name="p1")
    lock.acquire()
    try:
        with pytest.raises(LockAcquisitionError):
            container.session_mgr.launch_profile("p2")
    finally:
        lock.release()


def test_cli_end_to_end_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "cli_data"))
    mem_kr = MemoryKeyringBackend()
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._get_backend", lambda self: mem_kr)

    runner = CliRunner()
    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert "ap v" in res_ver.stdout

    assert runner.invoke(app, ["add", "p1"]).exit_code == 0
    assert runner.invoke(app, ["add", "p2"]).exit_code == 0
    assert runner.invoke(app, ["use", "p1"]).exit_code == 0

    res_list = runner.invoke(app, ["--json", "list"])
    assert res_list.exit_code == 0
    data = json.loads(res_list.stdout)
    assert [d["name"] for d in data] == ["p1", "p2"]
    assert data[0]["selected"] is True

    assert runner.invoke(app, ["info", "p1"]).exit_code == 0
    assert runner.invoke(app, ["rename", "p2", "work"]).exit_code == 0
    assert runner.invoke(app, ["duplicate", "p1", "p3"]).exit_code == 0
    assert runner.invoke(app, ["backup", "p1"]).exit_code == 0
    assert runner.invoke(app, ["config", "set", "default-mode", "isolated"]).exit_code == 0
    assert runner.invoke(app, ["config", "show"]).exit_code == 0
    assert runner.invoke(app, ["--plain", "doctor"]).exit_code == 0
    assert runner.invoke(app, ["where"]).exit_code == 0
    assert runner.invoke(app, ["delete", "p3", "--yes"]).exit_code == 0
