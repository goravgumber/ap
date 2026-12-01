"""OS-native credential store adapter with Windows `go-keyring` UTF-8 compatibility."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
from typing import Protocol


class CredentialStoreUnavailableError(RuntimeError):
    """Raised when no secure OS credential backend is available."""


class KeyringBackend(Protocol):
    """Protocol matching `keyring` module operations for testability."""

    def get_password(self, service_name: str, username: str) -> str | None: ...
    def set_password(self, service_name: str, username: str, password: str) -> None: ...
    def delete_password(self, service_name: str, username: str) -> None: ...


class _Win32CredBridge:
    """Reads/writes Windows Credential Manager entries using UTF-8 blobs.

    Antigravity CLI (`agy.exe`) uses `go-keyring`, which stores its credential at:
      TargetName = "gemini:antigravity"
      UserName   = "antigravity"
      Blob       = UTF-8 encoded JSON

    Python's `keyring` (`WinVaultKeyring`) reads/writes UTF-16-LE blobs and uses
    different target-name conventions, which causes `agy.exe` and `keyring` to
    miss or corrupt each other's entries. This bridge uses Win32 `advapi32.dll`
    directly for `gemini:antigravity`.
    """

    TARGET_NAME = "gemini:antigravity"
    USER_NAME = "antigravity"
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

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

    @classmethod
    def get_global_token(cls) -> str | None:
        advapi32 = ctypes.windll.advapi32
        pcred_t = ctypes.POINTER(cls._CREDENTIALW)
        advapi32.CredReadW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.POINTER(pcred_t)]
        advapi32.CredReadW.restype = wt.BOOL
        advapi32.CredFree.argtypes = [ctypes.c_void_p]

        pcred = pcred_t()
        ok = advapi32.CredReadW(cls.TARGET_NAME, cls.CRED_TYPE_GENERIC, 0, ctypes.byref(pcred))
        if not ok:
            return None
        try:
            size = int(pcred.contents.CredentialBlobSize)
            if size <= 0 or not pcred.contents.CredentialBlob:
                return None
            raw = bytes((pcred.contents.CredentialBlob[i] & 0xFF) for i in range(size))
            for enc in ("utf-8", "utf-16-le"):
                try:
                    text = raw.decode(enc).strip("\x00").strip()
                    if text:
                        return text
                except UnicodeDecodeError:
                    continue
            return None
        finally:
            advapi32.CredFree(pcred)

    @classmethod
    def set_global_token(cls, token_json: str) -> None:
        advapi32 = ctypes.windll.advapi32
        advapi32.CredWriteW.argtypes = [ctypes.POINTER(cls._CREDENTIALW), wt.DWORD]
        advapi32.CredWriteW.restype = wt.BOOL

        raw = token_json.encode("utf-8")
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
            raise ctypes.WinError()

    @classmethod
    def delete_global_token(cls) -> bool:
        advapi32 = ctypes.windll.advapi32
        advapi32.CredDeleteW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD]
        advapi32.CredDeleteW.restype = wt.BOOL

        ok = advapi32.CredDeleteW(cls.TARGET_NAME, cls.CRED_TYPE_GENERIC, 0)
        if ok:
            return True
        err = ctypes.get_last_error()
        # ERROR_NOT_FOUND (1168) means already absent
        return err == 1168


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
        if self._use_win32_global_bridge():
            try:
                return _Win32CredBridge.get_global_token()
            except Exception:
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

    def delete_global_agy_token(self) -> bool:
        if self._use_win32_global_bridge():
            try:
                return _Win32CredBridge.delete_global_token()
            except Exception:
                return False
        backend = self._get_backend()
        try:
            backend.delete_password(self.AGY_SERVICE, self.AGY_USERNAME)
            return True
        except Exception:
            return self.get_global_agy_token() is None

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
