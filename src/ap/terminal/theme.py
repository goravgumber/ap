"""Rich console theme and color helpers."""

from __future__ import annotations

import os
import sys

from rich.console import Console
from rich.theme import Theme

AP_THEME = Theme(
    {
        "ap.brand": "bold bright_cyan",
        "ap.title": "bold white",
        "ap.muted": "dim white",
        "ap.ok": "bold green",
        "ap.warn": "bold yellow",
        "ap.err": "bold red",
        "ap.accent": "cyan",
    }
)


def create_console(no_color: bool = False, plain: bool = False) -> Console:
    """Create a Rich Console respecting `--no-color`, `--plain`, and `NO_COLOR`."""
    disable_color = no_color or plain or bool(os.environ.get("NO_COLOR"))
    # Avoid Unicode box-drawing issues on legacy Windows codepages unless UTF-8 is active
    legacy_windows = sys.platform == "win32" and not os.environ.get("WT_SESSION")
    return Console(
        theme=AP_THEME,
        no_color=disable_color,
        highlight=False,
        legacy_windows=legacy_windows if not plain else True,
    )


def status_style(status: str) -> str:
    return {
        "AVAILABLE": "ap.ok",
        "NEAR LIMIT": "ap.warn",
        "EXHAUSTED": "ap.err",
        "UNKNOWN": "ap.muted",
    }.get(status, "ap.muted")
