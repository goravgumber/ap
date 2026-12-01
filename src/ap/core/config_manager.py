"""Configuration and persistent selection state management."""

from __future__ import annotations

import json
from typing import Any

from ap.security.permissions import atomic_write_json
from ap.utils.paths import AppPaths

DEFAULT_CONFIG: dict[str, Any] = {
    "agy_path": None,
    "default_mode": "isolated",
    "quota_cache_ttl": 120,
    "auto_sync_interval": 3.0,
}

ALLOWED_CONFIG_KEYS = frozenset(DEFAULT_CONFIG.keys())


class ConfigManager:
    """Reads and writes `config.json` and `state.json`."""

    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths

    def load_config(self) -> dict[str, Any]:
        cfg = dict(DEFAULT_CONFIG)
        if self.paths.config_file.exists():
            try:
                raw = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if k in ALLOWED_CONFIG_KEYS:
                            cfg[k] = v
            except Exception:
                pass
        return cfg

    def get(self, key: str) -> Any:
        if key not in ALLOWED_CONFIG_KEYS:
            raise KeyError(f"Unknown config key '{key}'. Allowed: {', '.join(sorted(ALLOWED_CONFIG_KEYS))}")
        return self.load_config().get(key)

    def set(self, key: str, value: Any) -> dict[str, Any]:
        if key not in ALLOWED_CONFIG_KEYS:
            raise KeyError(f"Unknown config key '{key}'. Allowed: {', '.join(sorted(ALLOWED_CONFIG_KEYS))}")
        cfg = self.load_config()
        if key == "quota_cache_ttl":
            value = max(10, int(value))
        elif key == "auto_sync_interval":
            value = max(1.0, float(value))
        elif key == "default_mode" and value not in ("isolated", "unified"):
            raise ValueError("default_mode must be 'isolated' or 'unified'.")
        cfg[key] = value
        self.paths.ensure_base_dirs()
        atomic_write_json(self.paths.config_file, cfg, restrict=True)
        return cfg

    def load_state(self) -> dict[str, Any]:
        if self.paths.state_file.exists():
            try:
                raw = json.loads(self.paths.state_file.read_text(encoding="utf-8"))
                return raw if isinstance(raw, dict) else {}
            except Exception:
                return {}
        return {}

    def get_selected_profile(self) -> str | None:
        val = self.load_state().get("selected_profile")
        return val if isinstance(val, str) and val else None

    def set_selected_profile(self, profile_name: str | None) -> None:
        state = self.load_state()
        if profile_name:
            state["selected_profile"] = profile_name
        else:
            state.pop("selected_profile", None)
        self.paths.ensure_base_dirs()
        atomic_write_json(self.paths.state_file, state, restrict=True)
