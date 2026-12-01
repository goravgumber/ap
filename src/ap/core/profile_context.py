"""Profile execution context (environment isolation and unified-mode sync)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from ap.core.token_manager import TOKEN_RELPATHS
from ap.platforms.base import PlatformAdapter
from ap.utils.paths import AppPaths


class ProfileContext:
    """Prepares the environment and optional unified-mode directory sync for `agy`."""

    def __init__(self, paths: AppPaths, platform: PlatformAdapter) -> None:
        self.paths = paths
        self.platform = platform

    def build_env(self, profile_home: Path, mode: str = "isolated") -> dict[str, str]:
        base_env = dict(os.environ)
        if mode == "unified":
            return base_env
        return self.platform.build_isolated_env(base_env, profile_home)

    def swap_in_unified(self, profile_home: Path) -> None:
        """Copy profile `.gemini` state and token files into `real_home` for unified mode."""
        real_home = self.paths.real_home
        prof_gemini = profile_home / ".gemini"
        if prof_gemini.exists():
            src_cfg = prof_gemini / "config"
            if src_cfg.exists():
                dst_cfg = real_home / ".gemini" / "config"
                dst_cfg.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src_cfg, dst_cfg, dirs_exist_ok=True)

            src_cli = prof_gemini / "antigravity-cli"
            if src_cli.exists():
                dst_cli = real_home / ".gemini" / "antigravity-cli"
                dst_cli.mkdir(parents=True, exist_ok=True)
                for fname in ("jetski_state.pbtxt", "settings.json", "installation_id"):
                    f = src_cli / fname
                    if f.exists():
                        shutil.copy2(f, dst_cli / fname)
                src_cache = src_cli / "cache"
                if src_cache.exists():
                    shutil.copytree(src_cache, dst_cli / "cache", dirs_exist_ok=True)

        for rel in TOKEN_RELPATHS:
            src = profile_home / rel
            dst = real_home / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists():
                shutil.copy2(src, dst)
            elif dst.exists():
                dst.unlink(missing_ok=True)

    def save_back_unified(self, profile_home: Path) -> None:
        """Persist updated `.gemini` state and token files from `real_home` back to `profile_home`."""
        real_home = self.paths.real_home
        src_cfg = real_home / ".gemini" / "config"
        if src_cfg.exists():
            dst_cfg = profile_home / ".gemini" / "config"
            dst_cfg.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src_cfg, dst_cfg, dirs_exist_ok=True)

        cli_dir = real_home / ".gemini" / "antigravity-cli"
        if cli_dir.exists():
            dst_cli = profile_home / ".gemini" / "antigravity-cli"
            dst_cli.mkdir(parents=True, exist_ok=True)
            for fname in ("jetski_state.pbtxt", "settings.json", "installation_id"):
                f = cli_dir / fname
                if f.exists():
                    shutil.copy2(f, dst_cli / fname)
            src_cache = cli_dir / "cache"
            if src_cache.exists():
                shutil.copytree(src_cache, dst_cli / "cache", dirs_exist_ok=True)

        for rel in TOKEN_RELPATHS:
            src = real_home / rel
            dst = profile_home / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.exists():
                shutil.copy2(src, dst)
