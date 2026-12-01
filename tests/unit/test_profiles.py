"""Unit tests for ProfileManager CRUD, duplication, and auth isolation."""

from __future__ import annotations

import pytest
from tests.conftest import make_token_json

from ap.core.container import AppContainer
from ap.core.profile_manager import ProfileExistsError, ProfileNotFoundError


def test_add_list_rename_delete_profile(container: AppContainer) -> None:
    p1 = container.profile_mgr.add_profile("p1")
    assert p1.name == "p1"
    assert not p1.authenticated

    container.cred_store.set_profile_token("p1", make_token_json("a1@gmail.com"))
    container.cred_store.set_global_agy_token(make_token_json("unrelated@gmail.com"))
    container.config_mgr.set_selected_profile("p1")

    listed = container.profile_mgr.list_profiles()
    assert len(listed) == 1
    assert listed[0].email == "a1@gmail.com"
    assert listed[0].authenticated is True
    assert listed[0].is_selected is True

    renamed = container.profile_mgr.rename_profile("p1", "work")
    assert renamed.name == "work"
    assert renamed.email == "a1@gmail.com"
    assert container.config_mgr.get_selected_profile() == "work"
    assert container.cred_store.get_profile_token("p1") is None
    assert container.cred_store.get_profile_token("work") is not None

    container.profile_mgr.delete_profile("work")
    assert container.profile_mgr.list_profiles() == []
    assert container.cred_store.get_profile_token("work") is None
    # Unrelated global credential must remain untouched
    assert container.cred_store.get_global_agy_token() is not None


def test_duplicate_strips_credentials_and_tokens(container: AppContainer) -> None:
    p1 = container.profile_mgr.add_profile("p1")
    container.cred_store.set_profile_token("p1", make_token_json("a1@gmail.com"))
    tok_file = p1.home_dir / ".gemini" / "oauth_creds.json"
    tok_file.parent.mkdir(parents=True, exist_ok=True)
    tok_file.write_text('{"secret": "x"}', encoding="utf-8")

    cloned, stripped = container.profile_mgr.duplicate_profile("p1", "p2")
    assert cloned.name == "p2"
    assert cloned.authenticated is False
    assert cloned.email is None
    assert stripped >= 1
    assert container.cred_store.get_profile_token("p2") is None
    assert not (cloned.home_dir / ".gemini" / "oauth_creds.json").exists()


def test_duplicate_and_missing_errors(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    with pytest.raises(ProfileExistsError):
        container.profile_mgr.add_profile("p1")
    with pytest.raises(ProfileNotFoundError):
        container.profile_mgr.get_profile("missing")
