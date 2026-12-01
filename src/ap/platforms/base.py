"""Abstract base class for OS-specific platform adapters."""

from __future__ import annotations

import os
import shutil
from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path


class PlatformAdapter(ABC):
    """Encapsulates OS-specific executable discovery, isolation env, and process checks."""

    name: str = "base"

    def resolve_agy_executable(self, custom_path: str | None = None) -> Path | None:
        """Discover the `agy` executable in priority order:

        1. `AP_AGY_PATH` environment variable
        2. Configured `custom_path`
        3. `shutil.which("agy")`
        4. Platform-specific standard installation directories
        """
        env_path = os.environ.get("AP_AGY_PATH")
        if env_path:
            p = Path(env_path).expanduser()
            if self._is_executable_file(p):
                return p

        if custom_path:
            p = Path(custom_path).expanduser()
            if self._is_executable_file(p):
                return p

        found = shutil.which("agy")
        if found:
            p = Path(found)
            if self._is_executable_file(p):
                return p

        for candidate in self._fallback_agy_paths():
            if self._is_executable_file(candidate):
                return candidate

        return None

    @staticmethod
    def _is_executable_file(path: Path) -> bool:
        try:
            return path.is_file() and os.access(path, os.X_OK)
        except OSError:
            return False

    @abstractmethod
    def _fallback_agy_paths(self) -> list[Path]:
        """Return ordered fallback paths where `agy` may be installed."""

    @abstractmethod
    def build_isolated_env(
        self,
        base_env: Mapping[str, str],
        profile_home: Path,
    ) -> dict[str, str]:
        """Return a copy of `base_env` isolated to `profile_home`."""

    @abstractmethod
    def is_pid_running(self, pid: int) -> bool:
        """Return True if a process with `pid` is currently alive."""

    @abstractmethod
    def find_private_browser_command(self) -> list[str] | None:
        """Return argv prefix to open a URL in a private/incognito browser window."""

    @abstractmethod
    def open_url_private(self, url: str) -> bool:
        """Open `url` in a private/incognito browser window if possible."""

    def create_private_browser_shim(self, temp_dir: Path) -> Path | None:
        """Create a temporary `BROWSER` wrapper script for private OAuth sign-in."""
        cmd = self.find_private_browser_command()
        if not cmd:
            return None
        temp_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            shim = temp_dir / "ap-private-browser.cmd"
            quoted = " ".join(f'"{c}"' if " " in c or "\\" in c else c for c in cmd)
            shim.write_text(f'@echo off\r\n{quoted} "%~1"\r\n', encoding="utf-8")
            return shim
        import shlex

        shim = temp_dir / "ap-private-browser.sh"
        quoted = " ".join(shlex.quote(c) for c in cmd)
        shim.write_text(f'#!/bin/sh\nexec {quoted} "$1"\n', encoding="utf-8")
        shim.chmod(0o755)
        return shim
