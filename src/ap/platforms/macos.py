"""macOS platform adapter."""

from __future__ import annotations

import os
import subprocess
import webbrowser
from collections.abc import Mapping
from pathlib import Path

from ap.platforms.base import PlatformAdapter


class MacOSAdapter(PlatformAdapter):
    """macOS implementation with Homebrew/local binary discovery and Keychain awareness."""

    name = "macos"

    def _fallback_agy_paths(self) -> list[Path]:
        home = Path.home()
        return [
            home / ".local" / "bin" / "agy",
            Path("/opt/homebrew/bin/agy"),
            Path("/usr/local/bin/agy"),
            home / ".gemini" / "antigravity-cli" / "bin" / "agy",
        ]

    def build_isolated_env(
        self,
        base_env: Mapping[str, str],
        profile_home: Path,
    ) -> dict[str, str]:
        env = dict(base_env)
        for sub in (".config", ".local/share", ".cache", ".local/state"):
            (profile_home / sub).mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(profile_home)
        env["XDG_CONFIG_HOME"] = str(profile_home / ".config")
        env["XDG_DATA_HOME"] = str(profile_home / ".local" / "share")
        env["XDG_CACHE_HOME"] = str(profile_home / ".cache")
        env["XDG_STATE_HOME"] = str(profile_home / ".local" / "state")
        return env

    def is_pid_running(self, pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    def find_private_browser_command(self) -> list[str] | None:
        mac_apps = [
            ("/Applications/Google Chrome.app", ["open", "-na", "Google Chrome", "--args", "--incognito"]),
            ("/Applications/Brave Browser.app", ["open", "-na", "Brave Browser", "--args", "--incognito"]),
            ("/Applications/Microsoft Edge.app", ["open", "-na", "Microsoft Edge", "--args", "--inprivate"]),
            ("/Applications/Firefox.app", ["open", "-na", "Firefox", "--args", "--private-window"]),
            (str(Path.home() / "Applications" / "Google Chrome.app"), ["open", "-na", "Google Chrome", "--args", "--incognito"]),
        ]
        for app_path, cmd in mac_apps:
            if Path(app_path).exists():
                return cmd
        return None

    def open_url_private(self, url: str) -> bool:
        cmd = self.find_private_browser_command()
        if cmd:
            try:
                subprocess.Popen([*cmd, url], shell=False)
                return True
            except OSError:
                pass
        return webbrowser.open(url)
