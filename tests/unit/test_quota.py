"""Unit tests for QuotaManager (API parsing, caching, stale fallback, refresh)."""

from __future__ import annotations

import time
import urllib.error
from email.message import Message
from unittest.mock import patch

from tests.conftest import make_token_json

from ap.core.container import AppContainer
from ap.core.quota_manager import compute_quota_status, parse_summary_quotas


def test_quota_status_classification() -> None:
    assert compute_quota_status({"pct": 80}, {"pct": 100}, None, None) == "AVAILABLE"
    assert compute_quota_status({"pct": 25}, {"pct": 100}, None, None) == "NEAR LIMIT"
    assert compute_quota_status({"pct": 0}, {"pct": 100}, None, None) == "EXHAUSTED"
    assert compute_quota_status(None, None, None, None) == "UNKNOWN"


def test_parse_summary_quotas() -> None:
    sample = {
        "buckets": [
            {"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.72, "resetTime": "2026-12-01T20:00:00Z"},
            {"modelFamily": "claude", "window": "weekly", "remainingFraction": 0.15, "resetTime": "2026-12-05T00:00:00Z"},
        ]
    }
    c5h, cwk, g5h, gwk = parse_summary_quotas(sample)
    assert g5h == {"pct": 72, "reset_time": "2026-12-01T20:00:00Z"}
    assert cwk == {"pct": 15, "reset_time": "2026-12-05T00:00:00Z"}
    assert gwk is None
    assert c5h is None


def test_quota_live_cache_and_stale_fallback(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@gmail.com"))

    summary_resp = {
        "buckets": [
            {"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.9},
            {"modelFamily": "claude", "window": "weekly", "remainingFraction": 0.5},
        ]
    }

    with patch.object(container.quota_mgr, "_query_api", side_effect=[summary_resp, {"models": {}}]):
        res = container.quota_mgr.get_quota("p1", refresh=True)
    assert res.source == "live"
    assert res.status == "AVAILABLE"
    assert res.gemini_5h["pct"] == 90

    # Within TTL, second call uses memory cache without network
    res_cached = container.quota_mgr.get_quota("p1", refresh=False)
    assert res_cached.source == "live"  # in-memory live hit

    # Expire cache and simulate API failure -> returns stale cached metadata
    container.quota_mgr._mem_cache.clear()
    container.store.update_metadata(
        "p1",
        quota={
            "status": "AVAILABLE",
            "gemini_5h": {"pct": 90, "reset_time": None},
            "gemini_week": None,
            "claude_5h": None,
            "claude_week": {"pct": 50, "reset_time": None},
            "fetched_at": time.time() - 9999,
        },
    )
    with patch.object(container.quota_mgr, "_query_api", side_effect=OSError("timeout")):
        stale = container.quota_mgr.get_quota("p1", refresh=False)
    assert stale.source == "stale"
    assert stale.error == "api_unreachable_using_stale"


def test_quota_refreshes_on_401(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("p1@gmail.com", access_token="expired"))

    http_401 = urllib.error.HTTPError("https://example.com", 401, "Unauthorized", Message(), None)
    summary_resp = {"buckets": [{"modelFamily": "gemini", "window": "5h", "remainingFraction": 0.4}]}

    with (
        patch.object(container.quota_mgr, "_refresh_access_token", return_value="ya29.fresh") as mock_ref,
        patch.object(
            container.quota_mgr,
            "_query_api",
            side_effect=[http_401, summary_resp, {"models": {}}],
        ),
    ):
        res = container.quota_mgr.get_quota("p1", refresh=True)
    mock_ref.assert_called_once()
    assert res.source == "live"
    assert res.gemini_5h["pct"] == 40


def test_quota_unauthenticated_profile(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    res = container.quota_mgr.get_quota("p1", refresh=True)
    assert res.status == "UNKNOWN"
    assert res.source == "unavailable"
    assert res.error == "not_authenticated"
