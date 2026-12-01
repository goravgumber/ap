"""Unit tests for non-destructive legacy AGYP migration."""

from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import MemoryKeyringBackend, make_token_json

from ap.core.container import build_container


def test_legacy_migration_dry_run_and_execute(tmp_path: Path) -> None:
    fake_home = tmp_path / "user_home"
    legacy = fake_home / "agyp-profiles"
    p1_dir = legacy / "p1"
    (p1_dir / ".gemini" / "antigravity-cli").mkdir(parents=True)
    (p1_dir / ".gemini" / "antigravity-cli" / "settings.json").write_text('{"a": 1}', encoding="utf-8")
    (p1_dir / "keyring_token.json").write_text(make_token_json("legacy1@gmail.com"), encoding="utf-8")
    (legacy / ".meta").mkdir(parents=True)
    (legacy / ".meta" / "p1.json").write_text(
        json.dumps({"email": "legacy1@gmail.com", "created_at": "2026-01-01T00:00:00"}),
        encoding="utf-8",
    )

    container = build_container(data_dir=tmp_path / "ap_data", keyring_backend=MemoryKeyringBackend())
    # Point legacy dir to tmp_path/user_home/agyp-profiles
    object.__setattr__(container.paths, "real_home", fake_home)

    assert container.migration_mgr.has_legacy_profiles() is True
    plan = container.migration_mgr.plan()
    assert len(plan) == 1
    assert plan[0].name == "p1"
    assert plan[0].has_keyring_token is True
    assert plan[0].status == "ready"

    results = container.migration_mgr.execute()
    assert len(results) == 1
    assert results[0].status == "migrated"

    # Verify AP profile & OS credential store populated, and legacy dir untouched
    migrated = container.profile_mgr.get_profile("p1")
    assert migrated.authenticated is True
    assert migrated.email == "legacy1@gmail.com"
    assert (migrated.home_dir / ".gemini" / "antigravity-cli" / "settings.json").is_file()
    assert (p1_dir / "keyring_token.json").is_file()
