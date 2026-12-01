"""Token harvesting, pre-seeding, and safe keyring synchronization."""

from __future__ import annotations

import shutil
from pathlib import Path

from ap.core.profile_store import ProfileStore
from ap.security.credential_store import CredentialStore
from ap.security.secrets import safe_merge_token
from ap.utils.logging import get_logger

_log = get_logger("token_manager")

TOKEN_RELPATHS: tuple[Path, ...] = (
    Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token",
    Path(".gemini") / "oauth_creds.json",
    Path(".gemini") / "google_accounts.json",
)


class TokenManager:
    """Manages Antigravity token files inside profile sandboxes and syncs with `CredentialStore`."""

    def __init__(self, cred_store: CredentialStore, store: ProfileStore) -> None:
        self.cred_store = cred_store
        self.store = store

    def has_local_token_files(self, profile_home: Path) -> bool:
        return any((profile_home / rel).exists() for rel in TOKEN_RELPATHS)

    def collect_token_candidates(self, profile_home: Path) -> list[Path]:
        candidates = [profile_home / rel for rel in TOKEN_RELPATHS]
        agy_inner = profile_home / ".agy_accounts"
        if agy_inner.exists():
            try:
                for slot in agy_inner.iterdir():
                    if slot.is_dir():
                        for rel in TOKEN_RELPATHS:
                            candidates.append(slot / rel)
            except OSError:
                pass
        return candidates

    def preseed_agy_slots(self, profile_home: Path) -> None:
        """Copy canonical profile tokens into `.agy_accounts/<slot>/` before launching `agy`."""
        agy_inner = profile_home / ".agy_accounts"
        if not agy_inner.exists():
            return
        try:
            for slot in agy_inner.iterdir():
                if not slot.is_dir():
                    continue
                for rel in TOKEN_RELPATHS:
                    src = profile_home / rel
                    if src.is_file():
                        dst = slot / rel
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dst)
        except OSError as exc:
            _log.debug("preseed_agy_slots error: %s", exc)

    def harvest_newest_token_files(self, profile_home: Path, session_start_ts: float) -> None:
        """Copy the newest token files modified after `session_start_ts` back to canonical paths."""
        for rel in TOKEN_RELPATHS:
            canonical = profile_home / rel
            best_src: Path | None = None
            best_mtime = session_start_ts

            for candidate in self.collect_token_candidates(profile_home):
                if candidate.name != canonical.name:
                    continue
                try:
                    mtime = candidate.stat().st_mtime
                    if mtime > best_mtime:
                        best_mtime = mtime
                        best_src = candidate
                except OSError:
                    pass

            if best_src is not None and best_src != canonical:
                canonical.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(best_src, canonical)

    def strip_auth_files(self, profile_home: Path) -> int:
        """Remove ONLY identified auth artifacts inside `profile_home`.

        Preserves `.gemini/config/`, `settings.json`, `installation_id`, `cache/`,
        conversations, and other unrelated user state.
        """
        stripped = 0
        for rel in TOKEN_RELPATHS:
            p = profile_home / rel
            if p.is_file():
                p.unlink(missing_ok=True)
                stripped += 1

        for legacy_name in ("keyring_token.json", "keyring_token.json.bak", ".auth_saved"):
            lp = profile_home / legacy_name
            if lp.is_file():
                lp.unlink(missing_ok=True)
                stripped += 1

        agy_inner = profile_home / ".agy_accounts"
        if agy_inner.exists():
            try:
                for slot in agy_inner.iterdir():
                    if slot.is_dir():
                        for rel in TOKEN_RELPATHS:
                            t = slot / rel
                            if t.is_file():
                                t.unlink(missing_ok=True)
                                stripped += 1
            except OSError:
                pass

        return stripped

    def sync_global_keyring_to_profile(
        self,
        profile_name: str,
        stale_token: str | None = None,
    ) -> tuple[bool, str]:
        """Read global `gemini:antigravity` token and safely merge into `profile_name`'s store."""
        existing_tok = self.cred_store.get_profile_token(profile_name)
        meta = self.store.load_metadata(profile_name)
        bound_email = meta.email

        live_tok = self.cred_store.get_global_agy_token()
        if not live_tok:
            return False, "no_live_token"

        if not existing_tok and stale_token and live_tok == stale_token:
            return False, "stale_token_ignored"

        merged_tok, email, status = safe_merge_token(
            live_tok,
            existing_tok_str=existing_tok,
            bound_email=bound_email,
        )
        if not merged_tok:
            _log.warning("Token sync rejected for profile '%s': %s", profile_name, status)
            return False, status

        if merged_tok != existing_tok:
            self.cred_store.set_profile_token(profile_name, merged_tok)

        if email and email != meta.email:
            self.store.update_metadata(profile_name, email=email)

        return True, "ok"
