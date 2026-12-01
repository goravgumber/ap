"""Shared pytest fixtures for AP tests (never touches real OS credentials)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from ap.core.container import AppContainer, build_container


class MemoryKeyringBackend:
    """In-memory KeyringBackend for isolated, deterministic tests."""

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self._store.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self._store[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        if (service_name, username) not in self._store:
            raise KeyError((service_name, username))
        del self._store[(service_name, username)]


class UnavailableKeyringBackend:
    """Simulates an environment with no OS credential store."""

    def get_password(self, service_name: str, username: str) -> str | None:
        raise RuntimeError("No keyring backend")

    def set_password(self, service_name: str, username: str, password: str) -> None:
        raise RuntimeError("No keyring backend")

    def delete_password(self, service_name: str, username: str) -> None:
        raise RuntimeError("No keyring backend")


@pytest.fixture()
def memory_keyring() -> MemoryKeyringBackend:
    return MemoryKeyringBackend()


@pytest.fixture()
def container(tmp_path: Path, memory_keyring: MemoryKeyringBackend) -> AppContainer:
    return build_container(data_dir=tmp_path / "ap_data", keyring_backend=memory_keyring)


@pytest.fixture()
def mock_agy_exe(tmp_path: Path) -> Path:
    """Create a cross-platform mock `agy` executable that writes env/cwd/args to a JSON file."""
    script = tmp_path / "mock_agy.py"
    script.write_text(
        """
import json, os, sys
out_file = os.environ.get("AP_TEST_OUTPUT")
payload = {
    "argv": sys.argv[1:],
    "cwd": os.getcwd(),
    "HOME": os.environ.get("HOME"),
    "USERPROFILE": os.environ.get("USERPROFILE"),
    "APPDATA": os.environ.get("APPDATA"),
    "LOCALAPPDATA": os.environ.get("LOCALAPPDATA"),
    "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME"),
}
if out_file:
    with open(out_file, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
sys.exit(int(os.environ.get("AP_TEST_EXIT_CODE", "0")))
""".strip(),
        encoding="utf-8",
    )

    if os.name == "nt":
        wrapper = tmp_path / "agy.cmd"
        wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n',
            encoding="utf-8",
        )
    else:
        wrapper = tmp_path / "agy"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
    return wrapper


def make_token_json(
    email: str = "user@example.com",
    access_token: str = "ya29.test-access",
    refresh_token: str = "1//test-refresh",
    id_token: str | None = None,
) -> str:
    payload: dict = {
        "id_token_email": email,
        "auth_method": "oauth2",
        "token": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
        },
    }
    if id_token:
        payload["id_token"] = id_token
    return json.dumps(payload)
