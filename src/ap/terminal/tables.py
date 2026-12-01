"""Rich table builders for profiles, quotas, model-level usage, and diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone

from rich import box
from rich.table import Table
from rich.text import Text

from ap.core.profile_manager import ProfileSummary
from ap.core.quota_manager import ModelQuota, QuotaResult
from ap.terminal.theme import status_style
from ap.utils.formatting import format_reset_delta


def _fmt_bucket(bucket: dict | None) -> str:
    if not isinstance(bucket, dict) or bucket.get("pct") is None:
        return "—"
    pct = bucket["pct"]
    rst = format_reset_delta(bucket.get("reset_time"))
    if rst and pct < 100:
        return f"{pct}% ({rst})"
    return f"{pct}%"


def _fmt_family_summary(short_b: dict | None, week_b: dict | None) -> str:
    parts: list[str] = []
    if isinstance(short_b, dict) and short_b.get("pct") is not None:
        parts.append(f"5h:{_fmt_bucket(short_b)}")
    if isinstance(week_b, dict) and week_b.get("pct") is not None:
        parts.append(f"Wk:{_fmt_bucket(week_b)}")
    return " ".join(parts) if parts else "—"


def _auth_status_label(profile: ProfileSummary, quota: QuotaResult | None) -> tuple[str, str]:
    if not profile.authenticated:
        return "Not connected", "ap.muted"
    if quota and quota.status == "EXHAUSTED":
        return "Exhausted", "ap.err"
    if quota and quota.status == "NEAR LIMIT":
        return "Near limit", "ap.warn"
    return "Connected", "ap.ok"


def _list_usage_cell(profile: ProfileSummary, q: QuotaResult | None) -> str:
    if not profile.authenticated:
        return "—"
    if q is None or q.error == "offline_no_cache":
        return "Not fetched"
    if q.min_remaining_pct is not None:
        return f"{q.min_remaining_pct}% left [{q.source}]"
    if q.source == "unavailable":
        return "Unavailable"
    return "Not fetched"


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
        usage_str = _list_usage_cell(p, q)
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
        title="AP — USAGE OVERVIEW",
        box=box.ASCII if plain else box.ROUNDED,
        show_header=True,
        header_style="bold white",
    )
    table.add_column("PROFILE", style="bold white", no_wrap=True)
    table.add_column("GOOGLE ACCOUNT", style="cyan")
    table.add_column("GEMINI", justify="right", no_wrap=True)
    table.add_column("CLAUDE", justify="right", no_wrap=True)
    table.add_column("OTHER", justify="right", no_wrap=True)
    table.add_column("SOURCE", style="dim", no_wrap=True)
    table.add_column("STATUS", no_wrap=True)

    for p in profiles:
        q = quotas.get(p.name) or QuotaResult(
            profile=p.name,
            status="UNKNOWN",
            source="unavailable",
        )
        gem_str = _fmt_family_summary(q.gemini_5h, q.gemini_week)
        cla_str = _fmt_family_summary(q.claude_5h, q.claude_week)
        oth_str = _fmt_bucket(q.other_bucket)
        src_str = q.source
        if q.error and q.source in ("unavailable", "stale"):
            src_str = f"{q.source} ({q.error})"

        table.add_row(
            p.name,
            p.email or "—",
            gem_str,
            cla_str,
            oth_str,
            src_str,
            Text(q.status, style=status_style(q.status)),
        )
    return table


def _fmt_model_remaining(m: ModelQuota) -> str:
    if m.remaining_pct is not None:
        return f"{m.remaining_pct}%"
    if m.disabled:
        return "Disabled"
    return "Not reported"


def build_models_usage_table(
    profiles: list[ProfileSummary],
    quotas: dict[str, QuotaResult],
    plain: bool = False,
) -> Table:
    table = Table(
        title="AP — MODEL USAGE OVERVIEW",
        box=box.ASCII if plain else box.ROUNDED,
        show_header=True,
        header_style="bold white",
    )
    table.add_column("PROFILE", style="bold white", no_wrap=True)
    table.add_column("ACCOUNT", style="cyan", overflow="ellipsis", max_width=26)
    table.add_column("MODEL", overflow="fold")
    table.add_column("REMAINING", justify="right", no_wrap=True)
    table.add_column("RESET", no_wrap=True)
    table.add_column("STATUS", no_wrap=True)
    table.add_column("SOURCE", style="dim", no_wrap=True)

    for idx, p in enumerate(profiles):
        q = quotas.get(p.name) or QuotaResult(
            profile=p.name,
            status="UNKNOWN",
            source="unavailable",
        )
        acct = p.email or "—"
        if not q.models:
            reason = q.error or "No model quota data returned"
            table.add_row(
                p.name,
                acct,
                f"({reason})",
                "—",
                "—",
                Text(q.status, style=status_style(q.status)),
                q.source,
            )
        else:
            sorted_models = sorted(
                q.models,
                key=lambda m: (
                    0 if m.remaining_pct is not None else 1,
                    m.family,
                    m.display_name.lower(),
                ),
            )
            for m_idx, m in enumerate(sorted_models):
                rst = format_reset_delta(m.reset_time) if m.reset_time else "—"
                if not rst:
                    rst = "—"
                table.add_row(
                    p.name if m_idx == 0 else "",
                    acct if m_idx == 0 else "",
                    m.display_name or m.model_id,
                    _fmt_model_remaining(m),
                    rst,
                    Text(m.status, style=status_style(m.status)),
                    q.source if m_idx == 0 else "",
                )
        if idx < len(profiles) - 1:
            table.add_section()

    return table


def format_cache_age(fetched_at: float | None) -> str:
    if not fetched_at:
        return "Never"
    secs = max(0, int(datetime.now(timezone.utc).timestamp() - fetched_at))
    if secs < 60:
        return f"{secs}s ago"
    mins = secs // 60
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    return f"{hours}h {mins % 60}m ago"
