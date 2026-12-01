"""OS-native credential store adapter with hardened Windows `go-keyring` UTF-8 bridge."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import sys
from typing import Protocol


class CredentialStoreUnavailableError(RuntimeError):
    """Raised when no secure OS credential backend is available."""


class CredentialOperationError(RuntimeError):
    """Raised when reading, writing, or verifying a credential fails."""


class KeyringBackend(Protocol):
    """Protocol matching `keyring` module operations for testability."""

    def get_password(self, service_name: str, username: str) -> str | None: ...
    def set_password(self, service_name: str, username: str, password: str) -> None: ...
    def delete_password(self, service_name: str, username: str) -> None: ...


class _Win32CredBridge:
    """Reads/writes Windows Credential Manager entries using UTF-8 JSON blobs.

    Antigravity CLI (`agy.exe`) uses `go-keyring`, which stores its credential at:
      TargetName = "gemini:antigravity"
      UserName   = "antigravity"
      Blob       = UTF-8 encoded JSON
    """

    TARGET_NAME = "gemini:antigravity"
    USER_NAME = "antigravity"
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2
    ERROR_NOT_FOUND = 1168
    MAX_BLOB_BYTES = 2560  # Win32 CRED_MAX_CREDENTIAL_BLOB_SIZE (5 * 512)

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wt.DWORD),
            ("Type", wt.DWORD),
            ("TargetName", wt.LPWSTR),
            ("Comment", wt.LPWSTR),
            ("LastWritten", wt.FILETIME),
            ("CredentialBlobSize", wt.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
            ("Persist", wt.DWORD),
            ("AttributeCount", wt.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wt.LPWSTR),
            ("UserName", wt.LPWSTR),
        ]

    @staticmethod
    def _load_advapi32() -> ctypes.WinDLL:
        return ctypes.WinDLL("advapi32", use_last_error=True)

    @staticmethod
    def _decode_valid_json(raw: bytes) -> str | None:
        """Decode UTF-8 JSON (or UTF-16-LE only if valid even-length JSON object)."""
        try:
            text = raw.decode("utf-8").strip("\x00").strip()
            if text and isinstance(json.loads(text), dict):
                return text
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            pass

        if len(raw) % 2 == 0:
            try:
                text16 = raw.decode("utf-16-le").strip("\x00").strip()
                if text16 and isinstance(json.loads(text16), dict):
                    return text16
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                pass

        return None

    @classmethod
    def get_global_token(cls) -> str | None:
        advapi32 = cls._load_advapi32()
        pcred_t = ctypes.POINTER(cls._CREDENTIALW)
        advapi32.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(pcred_t)]
        advapi32.CredReadW.restype = wt.BOOL
        advapi32.CredFree.argtypes = [ctypes.c_void_p]

        pcred = pcred_t()
        ok = advapi32.CredReadW(cls.TARGET_NAME, cls.CRED_TYPE_GENERIC, 0, ctypes.byref(pcred))
        if not ok:
            err = ctypes.get_last_error()
            if err == cls.ERROR_NOT_FOUND:
                return None
            raise CredentialOperationError(
                f"Win32 CredReadW failed for '{cls.TARGET_NAME}' (error {err})."
            )
        try:
            size = int(pcred.contents.CredentialBlobSize)
            if size <= 0 or not pcred.contents.CredentialBlob:
                return None
            raw = ctypes.string_at(pcred.contents.CredentialBlob, size)
            return cls._decode_valid_json(raw)
        finally:
            advapi32.CredFree(pcred)

    @classmethod
    def set_global_token(cls, token_json: str) -> None:
        raw = token_json.encode("utf-8")
        if len(raw) > cls.MAX_BLOB_BYTES:
            raise CredentialOperationError(
                f"Credential payload ({len(raw)} bytes) exceeds Windows Credential Manager "
                f"limit of {cls.MAX_BLOB_BYTES} bytes."
            )

        advapi32 = cls._load_advapi32()
        advapi32.CredWriteW.argtypes = [ctypes.POINTER(cls._CREDENTIALW), wt.DWORD]
        advapi32.CredWriteW.restype = wt.BOOL

        buf = (ctypes.c_byte * len(raw)).from_buffer_copy(raw)
        cred = cls._CREDENTIALW()
        cred.Flags = 0
        cred.Type = cls.CRED_TYPE_GENERIC
        cred.TargetName = cls.TARGET_NAME
        cred.Comment = None
        cred.CredentialBlobSize = len(raw)
        cred.CredentialBlob = buf
        cred.Persist = cls.CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.Attributes = None
        cred.TargetAlias = None
        cred.UserName = cls.USER_NAME

        if not advapi32.CredWriteW(ctypes.byref(cred), 0):
            err = ctypes.get_last_error()
            raise CredentialOperationError(
                f"Win32 CredWriteW failed for '{cls.TARGET_NAME}' (error {err})."
            )

        read_back = cls.get_global_token()
        if read_back != token_json.strip():
            raise CredentialOperationError(
                f"Win32 CredWriteW read-back verification failed for '{cls.TARGET_NAME}'."
            )

    @classmethod
    def delete_global_token(cls) -> bool:
        advapi32 = cls._load_advapi32()
        advapi32.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
        advapi32.CredDeleteW.restype = wt.BOOL

        ok = advapi32.CredDeleteW(cls.TARGET_NAME, cls.CRED_TYPE_GENERIC, 0)
        if not ok:
            err = ctypes.get_last_error()
            if err != cls.ERROR_NOT_FOUND:
                return False

        try:
            return cls.get_global_token() is None
        except CredentialOperationError:
            return False


class CredentialStore:
    """Manages AP-namespaced profile credentials and transactional global `agy` credentials."""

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

            kr = keyring.get_keyring()
            cls_name = kr.__class__.__name__.lower() if kr is not None else ""
            if kr is None or "fail" in cls_name or "null" in cls_name:
                raise CredentialStoreUnavailableError(
                    "No secure OS credential store backend is available."
                )
            return keyring
        except CredentialStoreUnavailableError:
            raise
        except Exception as exc:
            raise CredentialStoreUnavailableError(
                f"Secure OS credential store is unavailable: {exc}"
            ) from exc

    def _use_win32_global_bridge(self) -> bool:
        return self._backend is None and sys.platform == "win32"

    def backend_name(self) -> str:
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
        read_back = self.get_profile_token(profile_name)
        if read_back != token_json:
            raise CredentialOperationError(
                f"Credential read-back verification failed for profile '{profile_name}'."
            )

    def delete_profile_token(self, profile_name: str) -> bool:
        backend = self._get_backend()
        try:
            backend.delete_password(self.AP_SERVICE, self._profile_key(profile_name))
            return self.get_profile_token(profile_name) is None
        except Exception:
            return self.get_profile_token(profile_name) is None

    def rename_profile_token(self, old_name: str, new_name: str) -> None:
        tok = self.get_profile_token(old_name)
        if tok:
            self.set_profile_token(new_name, tok)
            self.delete_profile_token(old_name)

    # ── Global Antigravity credential (shared by agy) ─────────────────────────

    def get_global_agy_token(self) -> str | None:
        if self._use_win32_global_bridge():
            try:
                return _Win32CredBridge.get_global_token()
            except CredentialOperationError:
                return None
        backend = self._get_backend()
        try:
            return backend.get_password(self.AGY_SERVICE, self.AGY_USERNAME)
        except Exception:
            return None

    def set_global_agy_token(self, token_json: str) -> None:
        if self._use_win32_global_bridge():
            _Win32CredBridge.set_global_token(token_json)
            return
        backend = self._get_backend()
        backend.set_password(self.AGY_SERVICE, self.AGY_USERNAME, token_json)
        read_back = self.get_global_agy_token()
        if read_back != token_json:
            raise CredentialOperationError(
                "Global Antigravity credential read-back verification failed."
            )

    def delete_global_agy_token(self) -> bool:
        if self._use_win32_global_bridge():
            try:
                return _Win32CredBridge.delete_global_token()
            except Exception:
                return False
        backend = self._get_backend()
        try:
            backend.delete_password(self.AGY_SERVICE, self.AGY_USERNAME)
            return self.get_global_agy_token() is None
        except Exception:
            return self.get_global_agy_token() is None

    # ── Transaction backup of previous global credential ──────────────────────

    def save_tx_global_backup(self, token_json: str) -> None:
        backend = self._get_backend()
        backend.set_password(self.AP_SERVICE, self.TX_BACKUP_USERNAME, token_json)
        if self.get_tx_global_backup() != token_json:
            raise CredentialOperationError(
                "Transaction backup read-back verification failed."
            )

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
