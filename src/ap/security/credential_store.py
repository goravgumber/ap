"""OS-native credential store adapter using `keyring` with isolated AP namespaces."""

from __future__ import annotations

from typing import Protocol


class CredentialStoreUnavailableError(RuntimeError):
    """Raised when no secure OS credential backend is available."""


class KeyringBackend(Protocol):
    """Protocol matching `keyring` module operations for testability."""

    def get_password(self, service_name: str, username: str) -> str | None: ...
    def set_password(self, service_name: str, username: str, password: str) -> None: ...
    def delete_password(self, service_name: str, username: str) -> None: ...


class CredentialStore:
    """Manages AP-namespaced profile credentials and transactional global `agy` credentials.

    - Profile credentials are stored under `service="ap.antigravity-profiles"`,
      `username="profile:<name>"`.
    - Global `agy` credential (used by Antigravity itself) lives at
      `service="gemini"`, `username="antigravity"`.
    - Previous global credential backup during an active transaction lives at
      `service="ap.antigravity-profiles"`, `username="backup:previous_global"`.
    """

    AP_SERVICE = "ap.antigravity-profiles"
    AGY_SERVICE = "gemini"
    AGY_USERNAME = "antigravity"
    TX_BACKUP_USERNAME = "backup:previous_global"

    def __init__(self, backend: KeyringBackend | None = None) -> None:
        self._backend = backend

    def _get_backend(self) -> KeyringBackend:
        if self._backend is not None:
            return self._backend
        try:
            import keyring
            from keyring.errors import NoKeyringError

            kr = keyring.get_keyring()
            cls_name = kr.__class__.__name__.lower() if kr is not None else ""
            # Fail loudly if keyring fell back to the null/fail backend
            if kr is None or "fail" in cls_name or "null" in cls_name:
                raise CredentialStoreUnavailableError(
                    "No secure OS credential store backend is available."
                )
            # Touch backend type check
            _ = NoKeyringError
            return keyring
        except CredentialStoreUnavailableError:
            raise
        except Exception as exc:
            raise CredentialStoreUnavailableError(
                f"Secure OS credential store is unavailable: {exc}"
            ) from exc

    def backend_name(self) -> str:
        """Return a safe, human-readable name of the active credential backend."""
        if self._backend is not None:
            return self._backend.__class__.__name__
        try:
            import keyring

            return keyring.get_keyring().__class__.__name__
        except Exception as exc:
            return f"unavailable ({exc})"

    def is_available(self) -> bool:
        try:
            self._get_backend()
            return True
        except CredentialStoreUnavailableError:
            return False

    @classmethod
    def _profile_key(cls, profile_name: str) -> str:
        return f"profile:{profile_name}"

    # ── Profile-scoped credentials (AP-managed) ───────────────────────────────

    def get_profile_token(self, profile_name: str) -> str | None:
        backend = self._get_backend()
        try:
            return backend.get_password(self.AP_SERVICE, self._profile_key(profile_name))
        except Exception:
            return None

    def set_profile_token(self, profile_name: str, token_json: str) -> None:
        backend = self._get_backend()
        backend.set_password(self.AP_SERVICE, self._profile_key(profile_name), token_json)

    def delete_profile_token(self, profile_name: str) -> bool:
        backend = self._get_backend()
        try:
            backend.delete_password(self.AP_SERVICE, self._profile_key(profile_name))
            return True
        except Exception:
            return False

    def rename_profile_token(self, old_name: str, new_name: str) -> None:
        tok = self.get_profile_token(old_name)
        if tok:
            self.set_profile_token(new_name, tok)
            self.delete_profile_token(old_name)

    # ── Global Antigravity credential (shared by agy) ─────────────────────────

    def get_global_agy_token(self) -> str | None:
        backend = self._get_backend()
        try:
            return backend.get_password(self.AGY_SERVICE, self.AGY_USERNAME)
        except Exception:
            return None

    def set_global_agy_token(self, token_json: str) -> None:
        backend = self._get_backend()
        backend.set_password(self.AGY_SERVICE, self.AGY_USERNAME, token_json)

    def delete_global_agy_token(self) -> bool:
        backend = self._get_backend()
        try:
            backend.delete_password(self.AGY_SERVICE, self.AGY_USERNAME)
            return True
        except Exception:
            return False

    # ── Transaction backup of previous global credential ──────────────────────

    def save_tx_global_backup(self, token_json: str) -> None:
        backend = self._get_backend()
        backend.set_password(self.AP_SERVICE, self.TX_BACKUP_USERNAME, token_json)

    def get_tx_global_backup(self) -> str | None:
        backend = self._get_backend()
        try:
            return backend.get_password(self.AP_SERVICE, self.TX_BACKUP_USERNAME)
        except Exception:
            return None

    def clear_tx_global_backup(self) -> None:
        backend = self._get_backend()
        try:
            backend.delete_password(self.AP_SERVICE, self.TX_BACKUP_USERNAME)
        except Exception:
            pass
