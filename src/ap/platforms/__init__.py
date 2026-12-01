"""Platform abstraction layer for AP."""

from __future__ import annotations

import sys

from ap.platforms.base import PlatformAdapter
from ap.platforms.linux import LinuxAdapter
from ap.platforms.macos import MacOSAdapter
from ap.platforms.windows import WindowsAdapter


def get_platform_adapter(platform_name: str | None = None) -> PlatformAdapter:
    """Return the `PlatformAdapter` for the current (or specified) OS."""
    target = (platform_name or sys.platform).lower()
    if target.startswith("win"):
        return WindowsAdapter()
    if target == "darwin" or target == "macos":
        return MacOSAdapter()
    return LinuxAdapter()


__all__ = [
    "LinuxAdapter",
    "MacOSAdapter",
    "PlatformAdapter",
    "WindowsAdapter",
    "get_platform_adapter",
]
