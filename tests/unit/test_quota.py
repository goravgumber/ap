"""Unit tests for QuotaManager (model parsing, caching, error diagnostics, OAuth refresh)."""

from __future__ import annotations

import json
import time
import urllib.error
from email.message import Message
from io import BytesIO
from unittest.mock import patch

from tests.conftest import make_token_json

from ap.core.container import AppContainer
from ap.core.quota_manager import (
    compute_quota_status,
    parse_models_quotas,
    parse_summary_quotas,
)


def _http_err(code: int, body: dict | None = None, headers: dict | None = None) -> urllib.error.HTTPError:
    msg = Message()
    if headers:
        for k, v in headers.items():
            msg[k] = v
    fp = BytesIO(json.dumps(body).encode("utf-8")) if body is not None else BytesIO(b"{}")
    return urllib.error.HTTPError("https://example.com", code, f"HTTP {code}", msg, fp)


def test_quota_status_classification() -> None:
    assert compute_quota_status({"pct": 80}, {"pct": 100}, None, None) == "AVAILABLE"
    assert compute_quota_status({"pct": 25}, {"pct": 100}, None, None) == "NEAR LIMIT"
    assert compute_quota_status({"pct": 0}, {"pct": 100}, None, None) == "EXHAUSTED"
    assert compute_quota_status(None, None, None, None) == "UNKNOWN"


def test_parse_summary_quotas_top_level_and_groups() -> None:
    # Top-level buckets (GPT must NOT be classified as Claude)
    sample_top = {
        "buckets": [
            {"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.72, "resetTime": "2026-12-01T20:00:00Z"},
            {"modelFamily": "claude", "window": "weekly", "remainingFraction": 0.15, "resetTime": "2026-12-05T00:00:00Z"},
            {"modelFamily": "gpt", "window": "5h", "remainingFraction": 0.05},
        ]
    }
    c5h, cwk, g5h, gwk = parse_summary_quotas(sample_top)
    assert g5h == {"pct": 72, "reset_time": "2026-12-01T20:00:00Z"}
    assert cwk == {"pct": 15, "reset_time": "2026-12-05T00:00:00Z"}
    assert c5h is None  # gpt was not misclassified as claude

    # Real Antigravity groups[*].buckets schema
    sample_groups = {
        "groups": [
            {
                "displayName": "Gemini Models",
                "buckets": [
                    {"bucketId": "gemini-weekly", "window": "weekly", "remainingFraction": 0.78, "resetTime": "2026-12-08T09:35:21Z"},
                    {"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.91, "resetTime": "2026-12-01T23:22:00Z"},
                ],
            }
        ]
    }
    c5h2, cwk2, g5h2, gwk2 = parse_summary_quotas(sample_groups)
    assert g5h2 == {"pct": 91, "reset_time": "2026-12-01T23:22:00Z"}
    assert gwk2 == {"pct": 78, "reset_time": "2026-12-08T09:35:21Z"}


def test_parse_models_quotas_edge_cases() -> None:
    raw = {
        "gemini-3-flash": {
            "displayName": "Gemini 3 Flash",
            "quotaInfo": {"remainingFraction": 0.88, "resetTime": "2026-12-01T23:22:00Z"},
        },
        "gemini-3.5-flash-lite": {
            "displayName": "Gemini 3.5 Flash Lite",
            "quotaInfo": {"remainingFraction": 0},
        },
        "claude-sonnet-4-5": {
            "displayName": "Claude Sonnet 4.5",
            "quotaInfo": {"remainingFraction": 1},
        },
        "claude-opus-disabled": {
            "displayName": "Claude Opus",
            "disabled": True,
            "quotaInfo": None,
        },
        "gpt-4o": {
            "displayName": "GPT-4o",
            "modelProvider": "OPENAI",
            "quotaInfo": {"remainingFraction": 0.5, "resetTime": "not-a-timestamp"},
        },
        "tab_flash_lite_preview": {
            "quotaInfo": {"remainingFraction": "invalid-float"},
        },
        "no-quota-model": {
            "displayName": "No Quota Model",
        },
        "nan-model": {
            "quotaInfo": {"remainingFraction": float("nan")},
        },
    }
    models = {m.model_id: m for m in parse_models_quotas(raw)}
    assert models["gemini-3-flash"].family == "gemini"
    assert models["gemini-3-flash"].remaining_pct == 88
    assert models["gemini-3-flash"].status == "AVAILABLE"

    assert models["gemini-3.5-flash-lite"].remaining_pct == 0
    assert models["gemini-3.5-flash-lite"].status == "EXHAUSTED"

    assert models["claude-sonnet-4-5"].family == "claude"
    assert models["claude-sonnet-4-5"].remaining_pct == 100
    assert models["claude-sonnet-4-5"].reset_time is None

    assert models["claude-opus-disabled"].status == "UNAVAILABLE"
    assert models["claude-opus-disabled"].remaining_pct is None

    assert models["gpt-4o"].family == "openai"
    assert models["gpt-4o"].remaining_pct == 50
    assert models["gpt-4o"].reset_time is None  # malformed reset_time discarded safely

    assert models["tab_flash_lite_preview"].display_name == "tab_flash_lite_preview"
    assert models["tab_flash_lite_preview"].remaining_pct is None
    assert models["tab_flash_lite_preview"].status == "NOT_REPORTED"

    assert models["no-quota-model"].status == "NOT_REPORTED"
    assert models["nan-model"].remaining_pct is None


def test_quota_cache_live_stale_and_offline(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))

    summary_resp = {
        "groups": [
            {
                "displayName": "Gemini Models",
                "buckets": [{"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.9}],
            }
        ]
    }
    models_resp = {
        "models": {
            "gemini-3-flash": {
                "displayName": "Gemini 3 Flash",
                "quotaInfo": {"remainingFraction": 0.9},
            }
        }
    }

    # Missing cache + network=False -> offline_no_cache
    offline = container.quota_mgr.get_quota("p1", refresh=False, network=False)
    assert offline.source == "unavailable"
    assert offline.error == "offline_no_cache"

    # Missing cache + network=True -> fetches live
    with patch.object(container.quota_mgr, "_query_api", side_effect=[summary_resp, models_resp]):
        live = container.quota_mgr.get_quota("p1", refresh=False, network=True)
    assert live.source == "live"
    assert live.status == "AVAILABLE"
    assert len(live.models) == 1

    # Fresh cache hit -> returns cached without network
    cached = container.quota_mgr.get_quota("p1", refresh=False, network=True)
    assert cached.source == "cached"
    assert len(cached.models) == 1

    # Expired cache + network failure -> stale fallback
    container.quota_mgr._mem_cache.clear()
    meta = container.store.load_metadata("p1")
    assert meta.quota is not None
    meta.quota["fetched_at"] = time.time() - 9999
    container.store.update_metadata("p1", quota=meta.quota)

    with patch.object(container.quota_mgr, "_query_api", side_effect=TimeoutError("timed out")):
        stale = container.quota_mgr.get_quota("p1", refresh=False, network=True)
    assert stale.source == "stale"
    assert stale.error == "request_timeout"


def test_quota_partial_endpoint_success_preserves_models(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))

    models_resp = {
        "models": {
            "gemini-3-flash": {"displayName": "Gemini 3 Flash", "quotaInfo": {"remainingFraction": 0.65}}
        }
    }
    with patch.object(
        container.quota_mgr,
        "_query_api",
        side_effect=[_http_err(403), models_resp],
    ):
        res = container.quota_mgr.get_quota("p1", refresh=True)
    assert res.source == "live"
    assert res.summary_diag == "http_403_forbidden"
    assert res.models_diag == "ok"
    assert res.gemini_5h is not None and res.gemini_5h["pct"] == 65
    assert len(res.models) == 1


def test_quota_http_error_categories_and_429_retry(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com"))

    # 500 error
    with patch.object(container.quota_mgr, "_query_api", side_effect=_http_err(503)):
        r500 = container.quota_mgr.get_quota("p1", refresh=True)
    assert r500.error == "http_5xx_server_error"

    # 429 triggers 1 short retry then succeeds
    with (
        patch("time.sleep"),
        patch.object(
            container.quota_mgr,
            "_query_api",
            side_effect=[
                _http_err(429, headers={"Retry-After": "0.1"}),
                {"buckets": [{"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.5}]},
                {"models": {}},
            ],
        ),
    ):
        r429 = container.quota_mgr.get_quota("p1", refresh=True)
    assert r429.source == "live"
    assert r429.gemini_5h["pct"] == 50


def test_quota_401_refresh_success_and_missing_refresh_token(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com", access_token="expired"))

    summary_resp = {"buckets": [{"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.4}]}
    with (
        patch.object(container.quota_mgr, "_refresh_access_token", return_value=("ya29.fresh", "ok")) as mock_ref,
        patch.object(
            container.quota_mgr,
            "_query_api",
            side_effect=[_http_err(401), summary_resp, {"models": {}}],
        ),
    ):
        res = container.quota_mgr.get_quota("p1", refresh=True)
    mock_ref.assert_called_once()
    assert res.source == "live"
    assert res.gemini_5h["pct"] == 40

    # Missing refresh token -> clear diagnostic
    no_rt_tok = json.dumps({"id_token_email": "p2@example.com", "token": {"access_token": "ya29.x"}})
    container.profile_mgr.add_profile("p2")
    container.cred_store.set_profile_token("p2", no_rt_tok)
    with patch.object(container.quota_mgr, "_query_api", side_effect=_http_err(401)):
        r_no_rt = container.quota_mgr.get_quota("p2", refresh=True)
    assert r_no_rt.error == "refresh_token_missing"


def test_oauth_refresh_tries_multiple_client_pairs_on_invalid_client(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@example.com", refresh_token="1//rt1"))
    container.quota_mgr._oauth_pairs = [("bad-cid", "bad-sec"), ("good-cid", "good-sec")]

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"access_token": "ya29.refreshed"}).encode("utf-8")

    with patch(
        "urllib.request.urlopen",
        side_effect=[_http_err(401, {"error": "invalid_client"}), _Resp()],
    ):
        atk, diag = container.quota_mgr._refresh_access_token("p1", "1//rt1")

    assert atk == "ya29.refreshed"
    assert diag == "ok"
    assert container.quota_mgr._working_oauth_pair == ("good-cid", "good-sec")


def test_quota_unauthenticated_profile(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    res = container.quota_mgr.get_quota("p1", refresh=True)
    assert res.status == "UNKNOWN"
    assert res.source == "unavailable"
    assert res.error == "not_authenticated"
