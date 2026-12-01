"""Quota and model-level usage retrieval for Antigravity profiles."""

from __future__ import annotations

import json
import math
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ap.core.config_manager import ConfigManager
from ap.core.profile_store import ProfileStore
from ap.platforms.base import PlatformAdapter
from ap.security.credential_store import CredentialStore
from ap.security.secrets import extract_access_token, extract_refresh_token, safe_merge_token
from ap.utils.logging import get_logger

_log = get_logger("quota")

_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_MODELS_API_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:fetchAvailableModels"
_QUOTA_SUMMARY_API_URL = "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"


def _safe_parse_fraction(val: Any) -> float | None:
    """Safely parse a remaining fraction in [0.0, 1.0], returning None if invalid."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return max(0.0, min(1.0, num))


def _safe_parse_reset_time(val: Any) -> str | None:
    """Validate an ISO 8601 reset timestamp string; return None if malformed."""
    if not isinstance(val, str) or not val.strip():
        return None
    s = val.strip()
    try:
        norm = s[:-1] + "+00:00" if s.endswith("Z") else s
        datetime.fromisoformat(norm)
        return s
    except ValueError:
        return None


def _classify_model_family(model_id: str, model_info: dict[str, Any] | None = None) -> str:
    """Safely classify model family without conflating GPT/OpenAI with Claude."""
    mid = model_id.lower()
    provider = str((model_info or {}).get("modelProvider") or (model_info or {}).get("apiProvider") or "").lower()

    if "gemini" in mid or "google" in provider:
        return "gemini"
    if "claude" in mid or "anthropic" in provider:
        return "claude"
    if mid.startswith("gpt") or "openai" in mid or "openai" in provider:
        return "openai"
    return "other"


def _classify_bucket_status(pct: int | None, disabled: bool = False) -> str:
    if disabled:
        return "UNAVAILABLE"
    if pct is None:
        return "NOT_REPORTED"
    if pct <= 0:
        return "EXHAUSTED"
    if pct <= 25:
        return "NEAR LIMIT"
    return "AVAILABLE"


@dataclass
class ModelQuota:
    """Per-model quota entry preserved from `fetchAvailableModels`."""

    model_id: str
    display_name: str
    family: str
    remaining_fraction: float | None = None
    remaining_pct: int | None = None
    reset_time: str | None = None
    status: str = "NOT_REPORTED"
    disabled: bool = False
    model_provider: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "display_name": self.display_name,
            "family": self.family,
            "remaining_fraction": self.remaining_fraction,
            "remaining_pct": self.remaining_pct,
            "reset_time": self.reset_time,
            "status": self.status,
            "disabled": self.disabled,
            "model_provider": self.model_provider,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ModelQuota:
        return cls(
            model_id=str(data.get("model_id") or ""),
            display_name=str(data.get("display_name") or data.get("model_id") or ""),
            family=str(data.get("family") or "other"),
            remaining_fraction=data.get("remaining_fraction"),
            remaining_pct=data.get("remaining_pct"),
            reset_time=data.get("reset_time"),
            status=str(data.get("status") or "NOT_REPORTED"),
            disabled=bool(data.get("disabled", False)),
            model_provider=data.get("model_provider"),
        )


@dataclass
class QuotaResult:
    """Structured quota result with freshness, per-model quotas, and safe diagnostics."""

    profile: str
    status: str  # AVAILABLE | NEAR LIMIT | EXHAUSTED | UNKNOWN
    source: str  # live | cached | stale | unavailable
    gemini_5h: dict[str, Any] | None = None
    gemini_week: dict[str, Any] | None = None
    claude_5h: dict[str, Any] | None = None
    claude_week: dict[str, Any] | None = None
    other_bucket: dict[str, Any] | None = None
    models: list[ModelQuota] = field(default_factory=list)
    fetched_at: float | None = None
    error: str | None = None
    summary_diag: str | None = None
    models_diag: str | None = None
    refresh_diag: str | None = None

    @property
    def min_remaining_pct(self) -> int | None:
        pcts = [
            bucket["pct"]
            for bucket in (
                self.gemini_5h,
                self.gemini_week,
                self.claude_5h,
                self.claude_week,
                self.other_bucket,
            )
            if isinstance(bucket, dict) and isinstance(bucket.get("pct"), int)
        ]
        if not pcts and self.models:
            pcts = [m.remaining_pct for m in self.models if isinstance(m.remaining_pct, int)]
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
            "other": self.other_bucket,
            "models": [m.to_dict() for m in self.models],
            "fetched_at": self.fetched_at,
            "error": self.error,
            "diagnostics": {
                "summary": self.summary_diag,
                "models": self.models_diag,
                "refresh": self.refresh_diag,
            },
        }

    @classmethod
    def from_cached_dict(
        cls,
        profile: str,
        raw: dict[str, Any],
        source: str,
        error: str | None = None,
    ) -> QuotaResult:
        raw_models = raw.get("models")
        models: list[ModelQuota] = []
        if isinstance(raw_models, list):
            for item in raw_models:
                if isinstance(item, dict) and item.get("model_id"):
                    models.append(ModelQuota.from_dict(item))
        diags = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else {}
        return cls(
            profile=profile,
            status=str(raw.get("status") or "UNKNOWN"),
            source=source,
            gemini_5h=raw.get("gemini_5h"),
            gemini_week=raw.get("gemini_week"),
            claude_5h=raw.get("claude_5h"),
            claude_week=raw.get("claude_week"),
            other_bucket=raw.get("other"),
            models=models,
            fetched_at=raw.get("fetched_at"),
            error=error,
            summary_diag=diags.get("summary"),
            models_diag=diags.get("models"),
            refresh_diag=diags.get("refresh"),
        )


def compute_quota_status(
    g5h: dict[str, Any] | None,
    gwk: dict[str, Any] | None,
    c5h: dict[str, Any] | None,
    cwk: dict[str, Any] | None,
    other: dict[str, Any] | None = None,
    models: list[ModelQuota] | None = None,
) -> str:
    pcts = [
        b["pct"]
        for b in (g5h, gwk, c5h, cwk, other)
        if isinstance(b, dict) and isinstance(b.get("pct"), int)
    ]
    if not pcts and models:
        pcts = [m.remaining_pct for m in models if isinstance(m.remaining_pct, int)]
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
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
]:
    """Parse `retrieveUserQuotaSummary` response (`groups[*].buckets` or top-level `buckets`)."""
    c5h = cwk = g5h = gwk = None
    if not summary_data or not isinstance(summary_data, dict):
        return c5h, cwk, g5h, gwk

    bucket_entries: list[tuple[dict[str, Any], str]] = []

    top_buckets = summary_data.get("buckets") or summary_data.get("quotaBuckets") or []
    if isinstance(top_buckets, list):
        for b in top_buckets:
            if isinstance(b, dict):
                bucket_entries.append((b, ""))

    groups = summary_data.get("groups") or []
    if isinstance(groups, list):
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            grp_name = str(grp.get("displayName") or grp.get("name") or "").lower()
            grp_buckets = grp.get("buckets") or []
            if isinstance(grp_buckets, list):
                for b in grp_buckets:
                    if isinstance(b, dict):
                        bucket_entries.append((b, grp_name))

    for b, grp_name in bucket_entries:
        fam_raw = " ".join(
            str(b.get(k) or "")
            for k in ("bucketId", "modelFamily", "family", "quotaId", "name", "displayName")
        ).lower()
        fam = f"{fam_raw} {grp_name}".strip()
        win = str(
            b.get("window") or b.get("duration") or b.get("period") or b.get("bucketId") or b.get("quotaId") or ""
        ).lower()

        frac = _safe_parse_fraction(b.get("remainingFraction"))
        if frac is None and "remainingTokens" in b and "totalTokens" in b:
            try:
                if float(b["totalTokens"]) > 0:
                    frac = _safe_parse_fraction(float(b["remainingTokens"]) / float(b["totalTokens"]))
            except (TypeError, ValueError, ZeroDivisionError):
                frac = None
        if frac is None:
            continue

        pct = max(0, min(100, round(frac * 100)))
        rst = _safe_parse_reset_time(b.get("resetTime"))
        entry = {"pct": pct, "reset_time": rst}
        is_week = "week" in win or "7d" in win or "168h" in win

        if "claude" in fam or "anthropic" in fam:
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


def parse_models_quotas(models_dict: dict[str, Any] | None) -> list[ModelQuota]:
    """Parse all entries from `fetchAvailableModels` into `ModelQuota` objects."""
    if not models_dict or not isinstance(models_dict, dict):
        return []

    results: list[ModelQuota] = []
    for m_id, m_info in models_dict.items():
        if not isinstance(m_id, str) or not isinstance(m_info, dict):
            continue

        display_name = str(m_info.get("displayName") or m_id)
        disabled = bool(m_info.get("disabled", False))
        family = _classify_model_family(m_id, m_info)
        provider = m_info.get("modelProvider") or m_info.get("apiProvider")
        provider_str = str(provider) if provider is not None else None

        q_info = m_info.get("quotaInfo")
        frac: float | None = None
        pct: int | None = None
        rst: str | None = None

        if isinstance(q_info, dict):
            frac = _safe_parse_fraction(q_info.get("remainingFraction"))
            if frac is not None:
                pct = max(0, min(100, round(frac * 100)))
            rst = _safe_parse_reset_time(q_info.get("resetTime"))

        status = _classify_bucket_status(pct, disabled=disabled)
        results.append(
            ModelQuota(
                model_id=m_id,
                display_name=display_name,
                family=family,
                remaining_fraction=frac,
                remaining_pct=pct,
                reset_time=rst,
                status=status,
                disabled=disabled,
                model_provider=provider_str,
            )
        )
    return results


def aggregate_models_by_family(
    models: list[ModelQuota],
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
    dict[str, Any] | None,
]:
    """Derive (g5h, gwk, c5h, cwk, other_bucket) from parsed `ModelQuota` list."""
    g5h = gwk = c5h = cwk = other = None
    now = datetime.now(timezone.utc)

    for m in models:
        if m.remaining_pct is None:
            continue
        is_weekly = False
        if m.reset_time:
            try:
                norm = m.reset_time[:-1] + "+00:00" if m.reset_time.endswith("Z") else m.reset_time
                rst_dt = datetime.fromisoformat(norm)
                if rst_dt.tzinfo is None:
                    rst_dt = rst_dt.replace(tzinfo=timezone.utc)
                if (rst_dt - now).total_seconds() > 6 * 3600:
                    is_weekly = True
            except Exception:
                pass

        entry = {"pct": m.remaining_pct, "reset_time": m.reset_time}
        if m.family == "gemini":
            if is_weekly:
                if gwk is None or m.remaining_pct < gwk["pct"]:
                    gwk = entry
            else:
                if g5h is None or m.remaining_pct < g5h["pct"]:
                    g5h = entry
        elif m.family == "claude":
            if is_weekly:
                if cwk is None or m.remaining_pct < cwk["pct"]:
                    cwk = entry
            else:
                if c5h is None or m.remaining_pct < c5h["pct"]:
                    c5h = entry
        else:
            if other is None or m.remaining_pct < other["pct"]:
                other = entry

    return g5h, gwk, c5h, cwk, other


def parse_model_quota_both(
    models_dict: dict[str, Any] | None,
    prefix: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Backward-compatible family helper returning (5h_bucket, weekly_bucket)."""
    models = parse_models_quotas(models_dict)
    filtered = [m for m in models if m.model_id.lower().startswith(prefix.lower())]
    g5h, gwk, c5h, cwk, _ = aggregate_models_by_family(filtered)
    if prefix.lower().startswith("claude"):
        return c5h, cwk
    return g5h, gwk


def _classify_http_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 401:
            return "http_401_unauthorized"
        if exc.code == 403:
            return "http_403_forbidden"
        if exc.code == 429:
            return "http_429_rate_limited"
        if 500 <= exc.code < 600:
            return "http_5xx_server_error"
        return f"http_{exc.code}"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "request_timeout"
    if isinstance(exc, urllib.error.URLError):
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            return "request_timeout"
        return "network_unavailable"
    if isinstance(exc, (json.JSONDecodeError, ValueError)):
        return "malformed_api_response"
    return "network_unavailable"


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
        self._oauth_pairs: list[tuple[str, str]] | None = None
        self._working_oauth_pair: tuple[str, str] | None = None
        self._profile_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _lock_for_profile(self, profile_name: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._profile_locks.get(profile_name)
            if lock is None:
                lock = threading.Lock()
                self._profile_locks[profile_name] = lock
            return lock

    def _get_oauth_client_pairs(self) -> list[tuple[str, str]]:
        if self._oauth_pairs is not None:
            return self._oauth_pairs
        custom = self.config_mgr.get("agy_path")
        exe = self.platform.resolve_agy_executable(custom_path=custom)
        pairs: list[tuple[str, str]] = []
        if exe and Path(exe).is_file():
            try:
                data = Path(exe).read_bytes()
                cids = list(
                    dict.fromkeys(
                        m.decode("utf-8")
                        for m in re.findall(rb"([0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com)", data)
                    )
                )
                secs = list(
                    dict.fromkeys(
                        m.decode("utf-8")
                        for m in re.findall(rb"(GOCSPX-[A-Za-z0-9_-]{28})", data)
                    )
                )
                # Prioritize the Antigravity CLI client ID prefix (1071006060591-*)
                cids.sort(key=lambda c: (0 if c.startswith("1071006060591-") else 1))
                for cid in cids:
                    for sec in secs:
                        pairs.append((cid, sec))
            except OSError:
                pass
        self._oauth_pairs = pairs
        return pairs

    def _get_oauth_client_creds(self) -> tuple[str | None, str | None]:
        pairs = self._get_oauth_client_pairs()
        return pairs[0] if pairs else (None, None)

    def _refresh_access_token(self, profile_name: str, refresh_token: str) -> tuple[str | None, str]:
        if not refresh_token:
            return None, "refresh_token_missing"

        pairs: list[tuple[str, str]] = []
        if self._working_oauth_pair is not None:
            pairs.append(self._working_oauth_pair)
        for p in self._get_oauth_client_pairs():
            if p not in pairs:
                pairs.append(p)

        if not pairs:
            return None, "token_refresh_failed"

        last_err = "token_refresh_failed"
        for cid, sec in pairs:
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
                    self._working_oauth_pair = (cid, sec)
                    with self._lock_for_profile(profile_name):
                        tok_str = self.cred_store.get_profile_token(profile_name)
                        if tok_str:
                            t_data = json.loads(tok_str)
                            if isinstance(t_data.get("token"), dict):
                                t_data["token"]["access_token"] = new_atk
                                t_data["token"]["expiry"] = datetime.now(timezone.utc).isoformat()
                                meta_email = self.store.load_metadata(profile_name).email
                                merged, _, status = safe_merge_token(
                                    json.dumps(t_data),
                                    existing_tok_str=tok_str,
                                    bound_email=meta_email,
                                )
                                if merged and status == "ok":
                                    self.cred_store.set_profile_token(profile_name, merged)
                    return str(new_atk), "ok"
            except urllib.error.HTTPError as exc:
                err_code = ""
                try:
                    body = json.loads(exc.read().decode("utf-8", errors="ignore"))
                    err_code = str(body.get("error") or "")
                except Exception:
                    pass
                # Try next (cid, sec) pair if client_id/secret did not match
                if err_code in ("invalid_client", "unauthorized_client"):
                    last_err = "token_refresh_failed"
                    continue
                last_err = "token_refresh_failed"
                break
            except Exception as exc:
                _log.debug("Token refresh error for '%s': %s", profile_name, type(exc).__name__)
                last_err = _classify_http_error(exc)
                break

        return None, last_err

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
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("API response is not a JSON object")
        return data

    def _query_endpoint_with_429_retry(self, url: str, access_token: str) -> dict[str, Any]:
        for attempt in range(2):
            try:
                return self._query_api(url, access_token)
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and attempt == 0:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    delay = 0.5
                    if retry_after:
                        try:
                            delay = min(2.0, max(0.1, float(retry_after)))
                        except ValueError:
                            delay = 0.5
                    time.sleep(delay)
                    continue
                raise
        raise RuntimeError("unreachable")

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
                return QuotaResult(
                    profile=cached.profile,
                    status=cached.status,
                    source="cached",
                    gemini_5h=cached.gemini_5h,
                    gemini_week=cached.gemini_week,
                    claude_5h=cached.claude_5h,
                    claude_week=cached.claude_week,
                    other_bucket=cached.other_bucket,
                    models=list(cached.models),
                    fetched_at=cached.fetched_at,
                    error=cached.error,
                    summary_diag=cached.summary_diag,
                    models_diag=cached.models_diag,
                    refresh_diag=cached.refresh_diag,
                )

            meta = self.store.load_metadata(profile_name)
            if meta.quota and isinstance(meta.quota.get("fetched_at"), (int, float)):
                age = now - float(meta.quota["fetched_at"])
                if age < ttl or not network:
                    res = QuotaResult.from_cached_dict(
                        profile_name,
                        meta.quota,
                        source="cached" if age < ttl else "stale",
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
        if not tok_str:
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error="not_authenticated",
            )

        access_token = extract_access_token(tok_str)
        refresh_token = extract_refresh_token(tok_str)
        if not access_token:
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error="access_token_missing",
            )

        summary_data: dict[str, Any] | None = None
        models_data: dict[str, Any] | None = None
        summary_diag = "ok"
        models_diag = "ok"
        refresh_diag: str | None = None
        refreshed = False

        for _ in range(2):
            if summary_data is None:
                try:
                    summary_data = self._query_endpoint_with_429_retry(_QUOTA_SUMMARY_API_URL, access_token)
                    summary_diag = "ok"
                except urllib.error.HTTPError as exc:
                    if exc.code == 401 and not refreshed:
                        if not refresh_token:
                            summary_diag = "refresh_token_missing"
                        else:
                            new_atk, r_diag = self._refresh_access_token(profile_name, refresh_token)
                            refresh_diag = r_diag
                            if new_atk:
                                access_token = new_atk
                                refreshed = True
                                continue
                            summary_diag = r_diag
                    else:
                        summary_diag = _classify_http_error(exc)
                except Exception as exc:
                    summary_diag = _classify_http_error(exc)

            if models_data is None:
                try:
                    models_data = self._query_endpoint_with_429_retry(_MODELS_API_URL, access_token)
                    models_diag = "ok"
                except urllib.error.HTTPError as exc:
                    if exc.code == 401 and not refreshed:
                        if not refresh_token:
                            models_diag = "refresh_token_missing"
                        else:
                            new_atk, r_diag = self._refresh_access_token(profile_name, refresh_token)
                            refresh_diag = r_diag
                            if new_atk:
                                access_token = new_atk
                                refreshed = True
                                continue
                            models_diag = r_diag
                    else:
                        models_diag = _classify_http_error(exc)
                except Exception as exc:
                    models_diag = _classify_http_error(exc)
            break

        if summary_data is None and models_data is None:
            primary_err = summary_diag if summary_diag != "ok" else models_diag
            meta = self.store.load_metadata(profile_name)
            if meta.quota and isinstance(meta.quota.get("fetched_at"), (int, float)):
                stale = QuotaResult.from_cached_dict(
                    profile_name,
                    meta.quota,
                    source="stale",
                    error=primary_err,
                )
                stale.summary_diag = summary_diag
                stale.models_diag = models_diag
                stale.refresh_diag = refresh_diag
                return stale
            return QuotaResult(
                profile=profile_name,
                status="UNKNOWN",
                source="unavailable",
                error=primary_err,
                summary_diag=summary_diag,
                models_diag=models_diag,
                refresh_diag=refresh_diag,
            )

        s_c5h, s_cwk, s_g5h, s_gwk = parse_summary_quotas(summary_data)
        raw_models = models_data.get("models", {}) if isinstance(models_data, dict) else {}
        if models_data is not None and not isinstance(raw_models, dict):
            models_diag = "malformed_api_response"
            raw_models = {}

        parsed_models = parse_models_quotas(raw_models)
        m_g5h, m_gwk, m_c5h, m_cwk, m_other = aggregate_models_by_family(parsed_models)

        g5h = s_g5h or m_g5h
        gwk = s_gwk or m_gwk
        c5h = s_c5h or m_c5h
        cwk = s_cwk or m_cwk
        other_bucket = m_other

        status = compute_quota_status(g5h, gwk, c5h, cwk, other=other_bucket, models=parsed_models)
        has_any_quota = any(x is not None for x in (g5h, gwk, c5h, cwk, other_bucket)) or any(
            m.remaining_pct is not None for m in parsed_models
        )

        res = QuotaResult(
            profile=profile_name,
            status=status,
            source="live" if has_any_quota else "unavailable",
            gemini_5h=g5h,
            gemini_week=gwk,
            claude_5h=c5h,
            claude_week=cwk,
            other_bucket=other_bucket,
            models=parsed_models,
            fetched_at=now,
            error=None if has_any_quota else "quota_data_missing",
            summary_diag=summary_diag,
            models_diag=models_diag,
            refresh_diag=refresh_diag,
        )
        if has_any_quota:
            self._mem_cache[profile_name] = res
            self.store.update_metadata(
                profile_name,
                quota={
                    "status": res.status,
                    "gemini_5h": res.gemini_5h,
                    "gemini_week": res.gemini_week,
                    "claude_5h": res.claude_5h,
                    "claude_week": res.claude_week,
                    "other": res.other_bucket,
                    "models": [m.to_dict() for m in res.models],
                    "fetched_at": res.fetched_at,
                    "diagnostics": {
                        "summary": res.summary_diag,
                        "models": res.models_diag,
                        "refresh": res.refresh_diag,
                    },
                },
            )
        return res

    def batch_get_quotas(
        self,
        profile_names: list[str],
        refresh: bool = False,
        network: bool = True,
        max_workers: int = 8,
    ) -> dict[str, QuotaResult]:
        if not profile_names:
            return {}
        results: dict[str, QuotaResult] = {}
        with ThreadPoolExecutor(max_workers=min(max_workers, len(profile_names))) as pool:
            futures = {
                name: pool.submit(self.get_quota, name, refresh, network)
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
                        error=_classify_http_error(exc),
                    )
        return results
