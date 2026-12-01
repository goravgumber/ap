"""Formatting helpers for durations, timestamps, and sizes."""

from __future__ import annotations

from datetime import datetime, timezone


def format_reset_delta(reset_str: str | None) -> str:
    """Format an ISO 8601 reset timestamp into a concise relative duration."""
    if not reset_str:
        return ""
    try:
        normalized = reset_str[:-1] + "+00:00" if reset_str.endswith("Z") else reset_str
        reset_dt = datetime.fromisoformat(normalized)
        if reset_dt.tzinfo is None:
            reset_dt = reset_dt.replace(tzinfo=timezone.utc)
        diff = reset_dt - datetime.now(timezone.utc)
        total_seconds = int(diff.total_seconds())
        if total_seconds <= 0:
            return "now"
        mins = total_seconds // 60
        hours = mins // 60
        days = hours // 24
        if days > 0:
            return f"{days}d {hours % 24}h"
        if hours > 0:
            return f"{hours}h {mins % 60}m"
        return f"{max(1, mins)}m"
    except Exception:
        return ""


def format_bytes(size: int) -> str:
    """Format byte size into human-readable KB/MB/GB string."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{size / (1024 * 1024 * 1024):.2f} GB"


def format_timestamp_short(iso_str: str | None) -> str:
    """Format an ISO timestamp to YYYY-MM-DD HH:MM or '—'."""
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_str[:16]
