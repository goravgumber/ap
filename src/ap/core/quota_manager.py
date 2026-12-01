"""Quota and usage retrieval for Antigravity profiles (Gemini & Claude)."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ap.core.config_manager import ConfigManager
from ap.core.profile_store import ProfileStore
from ap.platforms.base import PlatformAdapter
from ap.security.credential_store import CredentialStore
from ap.security.secrets import extract_access_token, extract_refresh_token
from ap.utils.logging import get_logger

_log = get_logger("quota")

_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_MODELS_API_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:fetchAvailableModels"
_QUOTA_SUMMARY_API_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"


@dataclass
class QuotaResult:
    """Structured quota result with explicit freshness (`live`, `cached`, `stale`, `unavailable`)."""

    profile: str
    status: str  # AVAILABLE | NEAR LIMIT | EXHAUSTED | UNKNOWN
    source: str  # live | cached | stale | unavailable
    gemini_5h: dict[str, Any] | None = None
    gemini_week: dict[str, Any] | None = None
    claude_5h: dict[str, Any] | None = None
    claude_week: dict[str, Any] | None = None
    fetched_at: float | None = None
    error: str | None = None

    @property
    def min_remaining_pct(self) -> int | None:
        pcts = [
            bucket["pct"]
            for bucket in (self.gemini_5h, self.gemini_week, self.claude_5h, self.claude_week)
            if isinstance(bucket, dict) and isinstance(bucket.get("pct"), int)
        ]
        return min(pcts) if pcts else None

    @property
    def summary_pct_str(self) -> str:
        pct = self.min_remaining_pct
        return f"{pct}% left" if pct is not None else "Unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "status": self.status,
            "source": self.source,
            "gemini_5h": self.gemini_5h,
            "gemini_week": self.gemini_week,
            "claude_5h": self.claude_5h,
            "claude_week": self.claude_week,
            "fetched_at": self.fetched_at,
            "error": self.error,
        }


def compute_quota_status(
    g5h: dict[str, Any] | None,
    gwk: dict[str, Any] | None,
    c5h: dict[str, Any] | None,
    cwk: dict[str, Any] | None,
) -> str:
    pcts = [
        b["pct"]
        for b in (g5h, gwk, c5h, cwk)
        if isinstance(b, dict) and isinstance(b.get("pct"), int)
    ]
    if not pcts:
        return "UNKNOWN"
    lowest = min(pcts)
    if lowest <= 0:
        return "EXHAUSTED"
    if lowest <= 25:
        return "NEAR LIMIT"
    return "AVAILABLE"


def parse_summary_quotas(
    summary_data: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """Parse `retrieveUserQuotaSummary` response into (c5h, cwk, g5h, gwk)."""
    c5h = cwk = g5h = gwk = None
    if not summary_data or not isinstance(summary_data, dict):
        return c5h, cwk, g5h, gwk

    buckets = summary_data.get("buckets") or summary_data.get("quotaBuckets") or []
    if not isinstance(buckets, list):
        return c5h, cwk, g5h, gwk

    for b in buckets:
        if not isinstance(b, dict):
            continue
        fam = str(b.get("modelFamily") or b.get("family") or b.get("quotaId") or b.get("name") or "").lower()
        win = str(b.get("window") or b.get("duration") or b.get("period") or b.get("quotaId") or "").lower()
        frac = b.get("remainingFraction")
        if frac is None and "remainingTokens" in b and "totalTokens" in b and b["totalTokens"]:
            frac = b["remainingTokens"] / b["totalTokens"]
        if frac is None:
            continue

        pct = max(0, min(100, round(float(frac) * 100)))
        rst = b.get("resetTime")
        entry = {"pct": pct, "reset_time": rst}
        is_week = "week" in win or "7d" in win or "168h" in win

        if "claude" in fam or "anthropic" in fam or "gpt" in fam:
            if is_week:
                if cwk is None or pct < cwk["pct"]:
                    cwk = entry
            else:
                if c5h is None or pct < c5h["pct"]:
                    c5h = entry
        elif "gemini" in fam:
            if is_week:
                if gwk is None or pct < gwk["pct"]:
                    gwk = entry
            else:
                if g5h is None or pct < g5h["pct"]:
                    g5h = entry

    return c5h, cwk, g5h, gwk


def parse_model_quota_both(
    models_dict: dict[str, Any] | None,
    prefix: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Parse `fetchAvailableModels` into (5h_bucket, weekly_bucket) for a model family."""
    if not models_dict or not isinstance(models_dict, dict):
        return None, None

    q_5h: dict[str, Any] | None = None
    q_wk: dict[str, Any] | None = None
    now = datetime.now(timezone.utc)

    for m_id, m_info in models_dict.items():
        if not isinstance(m_info, dict) or not m_id.lower().startswith(prefix):
            continue
        q_info = m_info.get("quotaInfo")
        if not isinstance(q_info, dict) or "remainingFraction" not in q_info:
            continue

        pct = max(0, min(100, round(float(q_info["remainingFraction"]) * 100)))
        rst = q_info.get("resetTime")
        is_weekly = False
        if rst:
            try:
                norm = rst[:-1] + "+00:00" if rst.endswith("Z") else rst
                rst_dt = datetime.fromisoformat(norm)
                if rst_dt.tzinfo is None:
                    rst_dt = rst_dt.replace(tzinfo=timezone.utc)
                if (rst_dt - now).total_seconds() > 6 * 3600:
                    is_weekly = True
            except Exception:
                pass

        entry = {"pct": pct, "reset_time": rst}
        if is_weekly:
            if q_wk is None or pct < q_wk["pct"]:
                q_wk = entry
        else:
            if q_5h is None or pct < q_5h["pct"]:
                q_5h = entry

    return q_5h, q_wk


class QuotaManager:
    """Fetches, caches, and formats quota data without blocking or leaking secrets."""

    def __init__(
        self,
        store: ProfileStore,
        cred_store: CredentialStore,
        config_mgr: ConfigManager,
        platform: PlatformAdapter,
    ) -> None:
        self.store = store
        self.cred_store = cred_store
        self.config_mgr = config_mgr
        self.platform = platform
        self._mem_cache: dict[str, QuotaResult] = {}
        self._oauth_creds: tuple[str | None, str | None] | None = None

    def _get_oauth_client_creds(self) -> tuple[str | None, str | None]:
        if self._oauth_creds is not None:
            return self._oauth_creds
        custom = self.config_mgr.get("agy_path")
        exe = self.platform.resolve_agy_executable(custom_path=custom)
        cid = sec = None
        if exe and Path(exe).is_file():
            try:
                data = Path(exe).read_bytes()
                m_ids = re.findall(rb"([0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com)", data)
                if m_ids:
                    cid = m_ids[0].decode("utf-8")
                m_sec = re.findall(rb"(GOCSPX-[A-Za-z0-9_-]{28})", data)
                if m_sec:
                    sec = m_sec[0].decode("utf-8")
            except OSError:
                pass
        self._oauth_creds = (cid, sec)
        return self._oauth_creds

    def _refresh_access_token(self, profile_name: str, refresh_token: str) -> str | None:
        cid, sec = self._get_oauth_client_creds()
        if not cid or not sec or not refresh_token:
            return None
        try:
            payload = urllib.parse.urlencode(
                {
                    "client_id": cid,
                    "client_secret": sec,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                _OAUTH_TOKEN_URL,
                data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            new_atk = data.get("access_token")
            if new_atk:
                tok_str = self.cred_store.get_profile_token(profile_name)
                if tok_str:
                    try:
                        t_data = json.loads(tok_str)
                        if isinstance(t_data.get("token"), dict):
                            t_data["token"]["access_token"] = new_atk
                            t_data["token"]["expiry"] = datetime.now(timezone.utc).isoformat()
                            self.cred_store.set_profile_token(profile_name, json.dumps(t_data))
                    except Exception:
                        pass
                return str(new_atk)
        except Exception as exc:
            _log.debug("Token refresh failed for '%s': %s", profile_name, exc)
        return None

    @staticmethod
    def _query_api(url: str, access_token: str) -> dict[str, Any]:
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "User-Agent": "antigravity-cli",
            },
            data=b"{}",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_quota(
        self,
        profile_name: str,
        refresh: bool = False,
        network: bool = True,
    ) -> QuotaResult:
        ttl = int(self.config_mgr.get("quota_cache_ttl") or 120)
        now = time.time()

        if not refresh:
            cached = self._mem_cache.get(profile_name)
            if cached and cached.fetched_at and (now - cached.fetched_at < ttl):
                return cached

            meta = self.store.load_metadata(profile_name)
            if meta.quota and isinstance(meta.quota.get("fetched_at"), (int, float)):
                age = now - float(meta.quota["fetched_at"])
                if age < ttl or not network:
                    res = QuotaResult(
                        profile=profile_name,
                        status=meta.quota.get("status", "UNKNOWN"),
                        source="cached" if age < ttl else "stale",
                        gemini_5h=meta.quota.get("gemini_5h"),
                        gemini_week=meta.quota.get("gemini_week"),
                        claude_5h=meta.quota.get("claude_5h"),
                        claude_week=meta.quota.get("claude_week"),
                        fetched_at=meta.quota.get("fetched_at"),
                    )
                    self._mem_cache[profile_name] = res
                    return res

        if not network:
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error="offline_no_cache",
            )

        tok_str = self.cred_store.get_profile_token(profile_name)
        access_token = extract_access_token(tok_str)
        refresh_token = extract_refresh_token(tok_str)

        if not access_token:
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error="not_authenticated",
            )

        summary_data: dict[str, Any] | None = None
        models_data: dict[str, Any] | None = None
        refreshed = False

        for _ in range(2):
            try:
                if summary_data is None:
                    summary_data = self._query_api(_QUOTA_SUMMARY_API_URL, access_token)
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and refresh_token and not refreshed:
                    new_atk = self._refresh_access_token(profile_name, refresh_token)
                    if new_atk:
                        access_token = new_atk
                        refreshed = True
                        continue
            except Exception:
                pass

            try:
                if models_data is None:
                    models_data = self._query_api(_MODELS_API_URL, access_token)
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and refresh_token and not refreshed:
                    new_atk = self._refresh_access_token(profile_name, refresh_token)
                    if new_atk:
                        access_token = new_atk
                        refreshed = True
                        continue
            except Exception:
                pass
            break

        if summary_data is None and models_data is None:
            meta = self.store.load_metadata(profile_name)
            if meta.quota:
                return QuotaResult(
                    profile=profile_name,
                    status=meta.quota.get("status", "UNKNOWN"),
                    source="stale",
                    gemini_5h=meta.quota.get("gemini_5h"),
                    gemini_week=meta.quota.get("gemini_week"),
                    claude_5h=meta.quota.get("claude_5h"),
                    claude_week=meta.quota.get("claude_week"),
                    fetched_at=meta.quota.get("fetched_at"),
                    error="api_unreachable_using_stale",
                )
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error="api_unreachable",
            )

        s_c5h, s_cwk, s_g5h, s_gwk = parse_summary_quotas(summary_data)
        models = models_data.get("models", {}) if isinstance(models_data, dict) else {}
        m_g5h, m_gwk = parse_model_quota_both(models, "gemini")
        m_c5h, m_cwk = parse_model_quota_both(models, "claude")

        g5h = s_g5h or m_g5h
        gwk = s_gwk or m_gwk
        c5h = s_c5h or m_c5h
        cwk = s_cwk or m_cwk

        status = compute_quota_status(g5h, gwk, c5h, cwk)
        res = QuotaResult(
            profile=profile_name,
            status=status,
            source="live",
            gemini_5h=g5h,
            gemini_week=gwk,
            claude_5h=c5h,
            claude_week=cwk,
            fetched_at=now,
        )
        self._mem_cache[profile_name] = res
        self.store.update_metadata(
            profile_name,
            quota={
                "status": res.status,
                "gemini_5h": res.gemini_5h,
                "gemini_week": res.gemini_week,
                "claude_5h": res.claude_5h,
                "claude_week": res.claude_week,
                "fetched_at": res.fetched_at,
            },
        )
        return res

    def batch_get_quotas(
        self,
        profile_names: list[str],
        refresh: bool = False,
        max_workers: int = 8,
    ) -> dict[str, QuotaResult]:
        if not profile_names:
            return {}
        results: dict[str, QuotaResult] = {}
        with ThreadPoolExecutor(max_workers=min(max_workers, len(profile_names))) as pool:
            futures = {
                name: pool.submit(self.get_quota, name, refresh, True)
                for name in profile_names
            }
            for name, fut in futures.items():
                try:
                    results[name] = fut.result()
                except Exception as exc:
                    results[name] = QuotaResult(
                        profile=name,
                        status="UNKNOWN",
                        source="unavailable",
                        error=str(exc),
                    )
        return results
