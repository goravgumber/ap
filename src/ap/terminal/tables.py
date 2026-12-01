"""Rich table builders for profiles, quotas, and diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone

from rich import box
from rich.table import Table
from rich.text import Text

from ap.core.profile_manager import ProfileSummary
from ap.core.quota_manager import QuotaResult
from ap.terminal.theme import status_style
from ap.utils.formatting import format_reset_delta, format_timestamp_short


def _fmt_bucket(bucket: dict | None) -> str:
    if not isinstance(bucket, dict) or bucket.get("pct") is None:
        return "—"
    pct = bucket["pct"]
    rst = format_reset_delta(bucket.get("reset_time"))
    if rst and pct < 100:
        return f"{pct}% ({rst})"
    return f"{pct}%"


def _auth_status_label(profile: ProfileSummary, quota: QuotaResult | None) -> tuple[str, str]:
    if not profile.authenticated:
        return "Not connected", "ap.muted"
    if quota and quota.status == "EXHAUSTED":
        return "Exhausted", "ap.err"
    if quota and quota.status == "NEAR LIMIT":
        return "Near limit", "ap.warn"
    return "Connected", "ap.ok"


def build_profiles_table(
    profiles: list[ProfileSummary],
    quotas: dict[str, QuotaResult] | None = None,
    plain: bool = False,
) -> Table:
    table = Table(
        box=box.ASCII if plain else box.ROUNDED,
        show_header=True,
        header_style="bold white",
        expand=False,
    )
    table.add_column("PROFILE", style="bold white", no_wrap=True)
    table.add_column("GOOGLE ACCOUNT", style="cyan")
    table.add_column("USAGE", justify="right", no_wrap=True)
    table.add_column("AUTH STATUS", no_wrap=True)

    for p in profiles:
        marker = "* " if p.is_selected else "  "
        name_cell = f"{marker}{p.name}"
        account = p.email or ("(authenticated)" if p.authenticated else "—")
        q = quotas.get(p.name) if quotas else None
        if q and q.min_remaining_pct is not None:
            usage_str = q.summary_pct_str
            if q.source in ("cached", "stale"):
                usage_str += f" [{q.source}]"
        else:
            usage_str = "—"

        auth_label, auth_style = _auth_status_label(p, q)
        table.add_row(
            name_cell,
            account,
            usage_str,
            Text(auth_label, style=auth_style),
        )
    return table


def build_usage_table(
    profiles: list[ProfileSummary],
    quotas: dict[str, QuotaResult],
    plain: bool = False,
) -> Table:
    table = Table(
        box=box.ASCII if plain else box.ROUNDED,
        show_header=True,
        header_style="bold white",
    )
    table.add_column("PROFILE", style="bold white", no_wrap=True)
    table.add_column("GOOGLE ACCOUNT", style="cyan")
    table.add_column("GEMINI 5H", justify="right", no_wrap=True)
    table.add_column("GEMINI WK", justify="right", no_wrap=True)
    table.add_column("CLAUDE 5H", justify="right", no_wrap=True)
    table.add_column("CLAUDE WK", justify="right", no_wrap=True)
    table.add_column("REFRESHED", style="dim", no_wrap=True)
    table.add_column("SOURCE", style="dim", no_wrap=True)
    table.add_column("STATUS", no_wrap=True)

    for p in profiles:
        q = quotas.get(p.name) or QuotaResult(
            profile=p.name,
            status="UNKNOWN",
            source="unavailable",
        )
        refreshed = "—"
        if q.fetched_at:
            refreshed = format_timestamp_short(
                datetime.fromtimestamp(q.fetched_at, tz=timezone.utc).isoformat()
            )
        table.add_row(
            p.name,
            p.email or "—",
            _fmt_bucket(q.gemini_5h),
            _fmt_bucket(q.gemini_week),
            _fmt_bucket(q.claude_5h),
            _fmt_bucket(q.claude_week),
            refreshed,
            q.source,
            Text(q.status, style=status_style(q.status)),
        )
    return table
