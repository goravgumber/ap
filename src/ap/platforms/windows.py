"""Windows 10/11 platform adapter."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import webbrowser
from collections.abc import Mapping
from pathlib import Path

from ap.platforms.base import PlatformAdapter

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


class WindowsAdapter(PlatformAdapter):
    """Native Windows implementation (no Bash or symlink dependencies)."""

    name = "windows"

    @staticmethod
    def _is_executable_file(path: Path) -> bool:
        try:
            return path.is_file()
        except OSError:
            return False

    def _fallback_agy_paths(self) -> list[Path]:
        candidates: list[Path] = []
        local_app_data = os.environ.get("LOCALAPPDATA")
        user_profile = os.environ.get("USERPROFILE")
        program_files = os.environ.get("PROGRAMFILES")

        if local_app_data:
            candidates.append(Path(local_app_data) / "agy" / "bin" / "agy.exe")
            candidates.append(Path(local_app_data) / "Programs" / "agy" / "agy.exe")
        if user_profile:
            candidates.append(Path(user_profile) / ".gemini" / "antigravity-cli" / "bin" / "agy.exe")
            candidates.append(Path(user_profile) / ".gemini" / "bin" / "agy.exe")
            candidates.append(Path(user_profile) / ".local" / "bin" / "agy.exe")
        if program_files:
            candidates.append(Path(program_files) / "Antigravity" / "agy.exe")
        return candidates

    def build_isolated_env(
        self,
        base_env: Mapping[str, str],
        profile_home: Path,
    ) -> dict[str, str]:
        env = dict(base_env)
        roaming = profile_home / "AppData" / "Roaming"
        local = profile_home / "AppData" / "Local"
        profile_home.mkdir(parents=True, exist_ok=True)
        roaming.mkdir(parents=True, exist_ok=True)
        local.mkdir(parents=True, exist_ok=True)

        env["USERPROFILE"] = str(profile_home)
        env["HOME"] = str(profile_home)
        env["APPDATA"] = str(roaming)
        env["LOCALAPPDATA"] = str(local)
        return env

    def is_pid_running(self, pid: int) -> bool:
        if pid <= 0:
            return False
        if os.name != "nt":
            return False
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == _STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)

    def find_private_browser_command(self) -> list[str] | None:
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")

        candidates: list[tuple[list[Path | str], str]] = [
            (
                [
                    Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                    "msedge",
                ],
                "--inprivate",
            ),
            (
                [
                    Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
                    Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
                    Path(local) / "Google" / "Chrome" / "Application" / "chrome.exe" if local else Path(""),
                    "chrome",
                ],
                "--incognito",
            ),
            (
                [
                    Path(pf) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
                    Path(local) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe" if local else Path(""),
                    "brave",
                ],
                "--incognito",
            ),
            (
                [
                    Path(pf) / "Mozilla Firefox" / "firefox.exe",
                    Path(pf86) / "Mozilla Firefox" / "firefox.exe",
                    "firefox",
                ],
                "--private-window",
            ),
        ]
        for paths, flag in candidates:
            for item in paths:
                if isinstance(item, str):
                    found = shutil.which(item)
                    if found:
                        return [found, flag]
                elif str(item) and item.is_file():
                    return [str(item), flag]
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
