"""CLI tests for `ap info`, `ap usage --all --models --refresh`, and `ap list`."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from tests.conftest import MemoryKeyringBackend, make_token_json
from typer.testing import CliRunner

from ap.cli import app
from ap.core.quota_manager import QuotaManager


def _setup_four_profiles(runner: CliRunner, mem_kr: MemoryKeyringBackend) -> None:
    for idx in range(1, 5):
        name = f"p{idx}"
        assert runner.invoke(app, ["add", name]).exit_code == 0
        mem_kr.set_password(
            "ap.antigravity-profiles",
            f"profile:{name}",
            make_token_json(f"acct{idx}@example.com", access_token=f"ya29.acct{idx}"),
        )


def test_info_fetches_live_when_uncached_and_respects_cached_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "cli_data"))
    mem_kr = MemoryKeyringBackend()
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._get_backend", lambda self: mem_kr)
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._use_win32_global_bridge", lambda self: False)

    runner = CliRunner()
    assert runner.invoke(app, ["add", "p1"]).exit_code == 0
    mem_kr.set_password(
        "ap.antigravity-profiles",
        "profile:p1",
        make_token_json("acct1@example.com", access_token="ya29.acct1"),
    )

    # `--cached` with no cache must NOT make network calls
    with patch.object(QuotaManager, "_query_api", side_effect=AssertionError("network called!")) as m_api:
        res_cached = runner.invoke(app, ["info", "p1", "--cached"])
        assert res_cached.exit_code == 0
        assert "Unavailable" in res_cached.stdout
        m_api.assert_not_called()

    # Mutually exclusive flags rejected
    res_both = runner.invoke(app, ["info", "p1", "--refresh", "--cached"])
    assert res_both.exit_code == 1

    # Default `ap info p1` fetches live when cache is missing
    summary_resp = {"groups": [{"displayName": "Gemini", "buckets": [{"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.72}]}]}
    models_resp = {
        "models": {
            "gemini-3-flash": {"displayName": "Gemini 3 Flash", "quotaInfo": {"remainingFraction": 0.72}},
            "claude-sonnet-4": {"displayName": "Claude Sonnet 4", "quotaInfo": {"remainingFraction": 0.35}},
        }
    }
    with patch.object(QuotaManager, "_query_api", side_effect=[summary_resp, models_resp]):
        res_live = runner.invoke(app, ["info", "p1", "--models"])
    assert res_live.exit_code == 0
    assert "72%" in res_live.stdout
    assert "Gemini 3 Flash" in res_live.stdout
    assert "Claude Sonnet 4" in res_live.stdout


def test_usage_all_models_refresh_across_four_accounts_with_one_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AP_DATA_DIR", str(tmp_path / "cli_data"))
    mem_kr = MemoryKeyringBackend()
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._get_backend", lambda self: mem_kr)
    monkeypatch.setattr("ap.security.credential_store.CredentialStore._use_win32_global_bridge", lambda self: False)

    runner = CliRunner()
    _setup_four_profiles(runner, mem_kr)

    def _fake_query(url: str, atk: str):
        if atk == "ya29.acct2":
            raise TimeoutError("simulated timeout for p2")
        pct_map = {"ya29.acct1": 0.85, "ya29.acct3": 0.20, "ya29.acct4": 1.0}
        frac = pct_map.get(atk, 0.5)
        if "retrieveUserQuotaSummary" in url:
            return {"groups": [{"displayName": "Gemini", "buckets": [{"bucketId": "gemini-5h", "window": "5h", "remainingFraction": frac}]}]}
        return {
            "models": {
                "gemini-3-flash": {"displayName": "Gemini 3 Flash", "quotaInfo": {"remainingFraction": frac}},
                "gpt-4o": {"displayName": "GPT-4o", "modelProvider": "OPENAI", "quotaInfo": {"remainingFraction": 0.55}},
            }
        }

    with patch.object(QuotaManager, "_query_api", side_effect=_fake_query):
        res_tbl = runner.invoke(
            app,
            ["--plain", "usage", "--all", "--models", "--refresh"],
            env={"COLUMNS": "140"},
        )
    assert res_tbl.exit_code == 0
    assert "AP - MODEL USAGE OVERVIEW" in res_tbl.stdout or "AP — MODEL USAGE OVERVIEW" in res_tbl.stdout
    assert "Gemini 3 Flash" in res_tbl.stdout
    assert "GPT-4o" in res_tbl.stdout
    assert "request_timeout" in res_tbl.stdout  # p2 failure shown cleanly without breaking p1/p3/p4

    # JSON output includes profile and model identifiers
    with patch.object(QuotaManager, "_query_api", side_effect=_fake_query):
        res_json = runner.invoke(app, ["--json", "usage", "--all", "--models", "--refresh"])
    assert res_json.exit_code == 0
    parsed = json.loads(res_json.stdout)
    assert [row["profile"] for row in parsed] == ["p1", "p2", "p3", "p4"]
    assert parsed[0]["models"][0]["model_id"] in ("gemini-3-flash", "gpt-4o")
    assert parsed[1]["error"] == "request_timeout"
