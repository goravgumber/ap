"""Opt-in local status smoke check (does NOT perform real Google OAuth).

Run manually with:
    AP_RUN_REAL_TESTS=1 pytest tests/integration/test_manual_acceptance_guide.py -v -s
For full two-account OAuth verification, follow the manual acceptance checklist in docs/WINDOWS.md.
"""

from __future__ import annotations

import os

import pytest

from ap.core.container import build_container


@pytest.mark.skipif(
    os.environ.get("AP_RUN_REAL_TESTS") != "1",
    reason="Opt-in local inspection check (set AP_RUN_REAL_TESTS=1 to run manually)",
)
def test_local_profile_store_read_only_check() -> None:
    container = build_container()
    profiles = container.profile_mgr.list_profiles()
    assert isinstance(profiles, list)
