"""Unit tests for token merging, locking, crash recovery, and secret redaction."""

from __future__ import annotations

import json

import pytest
from tests.conftest import make_token_json

from ap.core.container import AppContainer
from ap.security.locking import GlobalAuthLock, LockAcquisitionError
from ap.security.secrets import extract_email, safe_merge_token
from ap.utils.logging import redact_secrets


def test_safe_merge_token_enforces_ownership_and_preserves_refresh() -> None:
    existing = make_token_json("owner@gmail.com", access_token="ya29.old", refresh_token="1//keep-me")
    refreshed_without_rt = json.dumps(
        {
            "id_token_email": "owner@gmail.com",
            "token": {"access_token": "ya29.new"},
        }
    )
    merged, email, status = safe_merge_token(refreshed_without_rt, existing, "owner@gmail.com")
    assert status == "ok"
    assert email == "owner@gmail.com"
    assert merged is not None
    parsed = json.loads(merged)
    assert parsed["token"]["access_token"] == "ya29.new"
    assert parsed["token"]["refresh_token"] == "1//keep-me"

    wrong_acct = make_token_json("other@gmail.com")
    rejected, _, err_status = safe_merge_token(wrong_acct, existing, "owner@gmail.com")
    assert rejected is None
    assert "mismatch" in err_status


def test_extract_email_from_jwt_payload() -> None:
    import base64

    header = base64.urlsafe_b64encode(b'{"alg":"RS256"}').decode().rstrip("=")
    body = base64.urlsafe_b64encode(b'{"email":"JwtUser@Example.com"}').decode().rstrip("=")
    tok = json.dumps({"id_token": f"{header}.{body}.sig"})
    assert extract_email(tok) == "jwtuser@example.com"


def test_global_auth_lock_prevents_concurrent_access(container: AppContainer) -> None:
    lock1 = GlobalAuthLock(container.paths.auth_lock_file, profile_name="p1")
    lock2 = GlobalAuthLock(container.paths.auth_lock_file, profile_name="p2")

    lock1.acquire()
    try:
        with pytest.raises(LockAcquisitionError) as exc_info:
            lock2.acquire()
        assert "p1" in str(exc_info.value)
    finally:
        lock1.release()

    lock2.acquire()
    lock2.release()


def test_recovery_restores_previous_global_credential(container: AppContainer) -> None:
    container.profile_mgr.add_profile("p1")
    prev_global = make_token_json("default@gmail.com", access_token="ya29.default")
    p1_tok = make_token_json("p1@gmail.com", access_token="ya29.p1")
    p1_updated = make_token_json("p1@gmail.com", access_token="ya29.p1-refreshed")

    container.cred_store.set_global_agy_token(prev_global)
    container.cred_store.set_profile_token("p1", p1_tok)

    # Begin transaction and simulate a crash with dead PID
    container.recovery_mgr.begin_transaction("p1", "isolated")
    container.cred_store.set_global_agy_token(p1_updated)
    tx = container.recovery_mgr.read_active_transaction()
    assert tx is not None
    tx["pid"] = 99999999  # dead PID
    tx["parent_pid"] = 99999999
    container.paths.active_tx_file.write_text(json.dumps(tx), encoding="utf-8")

    recovered = container.recovery_mgr.recover_if_interrupted()
    assert recovered == "p1"
    # Previous global credential restored, and p1 got its refreshed token
    assert container.cred_store.get_global_agy_token() == prev_global
    assert json.loads(container.cred_store.get_profile_token("p1") or "{}")["token"]["access_token"] == "ya29.p1-refreshed"
    assert not container.paths.active_tx_file.exists()


def test_secret_redaction_strips_tokens() -> None:
    sample = (
        'Authorization: Bearer ya29.secret-token-123 '
        '{"access_token": "ya29.abc", "refresh_token": "1//xyz", "client_secret": "GOCSPX-1234567890abcd"}'
    )
    redacted = redact_secrets(sample)
    assert "ya29.secret-token-123" not in redacted
    assert "ya29.abc" not in redacted
    assert "1//xyz" not in redacted
    assert "GOCSPX-1234567890abcd" not in redacted
    assert "[REDACTED]" in redacted
