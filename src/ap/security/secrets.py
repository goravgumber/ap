"""OAuth token parsing, validation, and safe merging (no secret logging)."""

from __future__ import annotations

import base64
import json
from typing import Any


def _parse_token_dict(token_str: str | dict[str, Any] | None) -> dict[str, Any] | None:
    if not token_str:
        return None
    if isinstance(token_str, dict):
        return token_str
    try:
        data = json.loads(token_str)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def extract_email_claim(token_str: str | dict[str, Any] | None) -> tuple[str | None, str]:
    """Extract an unverified email claim from token fields or unsigned JWT payload.

    Returns `(email, source_kind)` where `source_kind` is one of:
    - `'token_email_field'`
    - `'id_token_jwt_claim'`
    - `'none'`
    """
    data = _parse_token_dict(token_str)
    if not data:
        return None, "none"

    for key in ("id_token_email", "email"):
        val = data.get(key)
        if isinstance(val, str) and "@" in val:
            return val.strip().lower(), "token_email_field"

    tok_obj = data.get("token")
    if isinstance(tok_obj, dict):
        for key in ("id_token_email", "email"):
            val = tok_obj.get(key)
            if isinstance(val, str) and "@" in val:
                return val.strip().lower(), "token_email_field"

    id_token = data.get("id_token")
    if isinstance(id_token, str) and "." in id_token:
        try:
            parts = id_token.split(".")
            if len(parts) >= 2:
                padded = parts[1] + "=" * (-len(parts[1]) % 4)
                payload = json.loads(base64.urlsafe_b64decode(padded))
                email = payload.get("email")
                if isinstance(email, str) and "@" in email:
                    return email.strip().lower(), "id_token_jwt_claim"
        except Exception:
            pass
    return None, "none"


def extract_email(token_str: str | dict[str, Any] | None) -> str | None:
    """Extract normalized lowercase email claim from `id_token_email`, `email`, or JWT `id_token`."""
    email, _ = extract_email_claim(token_str)
    return email


def extract_access_token(token_str: str | dict[str, Any] | None) -> str | None:
    """Extract OAuth access_token if present."""
    data = _parse_token_dict(token_str)
    if not data:
        return None
    tok = data.get("token")
    if isinstance(tok, dict):
        val = tok.get("access_token")
        return val if isinstance(val, str) and val else None
    return None


def extract_refresh_token(token_str: str | dict[str, Any] | None) -> str | None:
    """Extract OAuth refresh_token if present."""
    data = _parse_token_dict(token_str)
    if not data:
        return None
    tok = data.get("token")
    if isinstance(tok, dict):
        val = tok.get("refresh_token")
        return val if isinstance(val, str) and val else None
    return None


def safe_merge_token(
    new_tok_str: str,
    existing_tok_str: str | None = None,
    bound_email: str | None = None,
) -> tuple[str | None, str | None, str]:
    """Safely merge a newly observed OAuth token with an existing profile token.

    Guarantees:
    1. If `bound_email` is known (or inferred from `existing_tok_str`), rejects tokens
       belonging to a different Google account or lacking an identifiable email.
    2. Preserves `refresh_token`, `id_token`, and `auth_method` from `existing_tok_str`
       when omitted by an OAuth access-token refresh response.
    """
    if not new_tok_str:
        return None, None, "empty_token"

    new_data = _parse_token_dict(new_tok_str)
    if new_data is None:
        return None, None, "invalid_token_json"

    new_email = extract_email(new_data)
    if not bound_email and existing_tok_str:
        bound_email = extract_email(existing_tok_str)

    if bound_email:
        bound_norm = bound_email.strip().lower()
        if new_email and new_email != bound_norm:
            return (
                None,
                None,
                f"mismatch: token belongs to {new_email}, profile is bound to {bound_norm}",
            )
        if not new_email:
            return (
                None,
                None,
                f"rejected: token has no identifiable email for bound profile ({bound_norm})",
            )

    existing_data = _parse_token_dict(existing_tok_str) or {}

    new_tok_obj = new_data.get("token")
    if not isinstance(new_tok_obj, dict):
        new_tok_obj = {}

    existing_tok_obj = existing_data.get("token")
    if not isinstance(existing_tok_obj, dict):
        existing_tok_obj = {}

    if not new_tok_obj.get("refresh_token") and existing_tok_obj.get("refresh_token"):
        new_tok_obj["refresh_token"] = existing_tok_obj["refresh_token"]

    merged = dict(new_data)
    merged["token"] = new_tok_obj

    if not merged.get("id_token") and existing_data.get("id_token"):
        merged["id_token"] = existing_data["id_token"]

    if not merged.get("auth_method") and existing_data.get("auth_method"):
        merged["auth_method"] = existing_data["auth_method"]

    final_email = bound_email.strip().lower() if bound_email else (new_email or extract_email(merged))
    if final_email:
        merged["id_token_email"] = final_email

    return json.dumps(merged), final_email, "ok"
