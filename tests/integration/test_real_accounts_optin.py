"""Opt-in integration test for real local Google account verification.

Run manually with:
    AP_RUN_REAL_TESTS=1 pytest tests/integration/test_real_accounts_optin.py -v -s
Never runs in CI or default pytest runs.
"""

from __future__ import annotations

import os

import pytest

from ap.core.container import build_container


@pytest.mark.skipif(
    os.environ.get("AP_RUN_REAL_TESTS") != "1",
    reason="Opt-in real account test (set AP_RUN_REAL_TESTS=1 to run manually)",
)
def test_real_profiles_status() -> None:
    container = build_container()
    profiles = container.profile_mgr.list_profiles()
    assert isinstance(profiles, list)
