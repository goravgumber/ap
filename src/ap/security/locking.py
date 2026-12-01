"""Cross-platform exclusive file lock for global Antigravity auth operations."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


class LockAcquisitionError(RuntimeError):
    """Raised when the global authentication lock is held by another active AP process."""

    def __init__(self, message: str, holder: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.holder = holder or {}


class GlobalAuthLock:
    """Non-blocking exclusive lock backed by `msvcrt.locking` (Windows) or `fcntl.flock` (POSIX)."""

    def __init__(self, lock_file: Path, profile_name: str = "") -> None:
        self.lock_file = lock_file
        self.meta_file = lock_file.with_suffix(".lock.meta")
        self.profile_name = profile_name
        self._fd: int | None = None

    def acquire(self) -> None:
        self.lock_file.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_RDWR
        fd = os.open(str(self.lock_file), flags, 0o600)
        try:
            self._lock_fd(fd)
        except OSError as exc:
            holder = self._read_holder()
            os.close(fd)
            holder_desc = ""
            if holder:
                p = holder.get("profile", "unknown")
                pid = holder.get("pid", "?")
                holder_desc = f" (held by profile '{p}', PID {pid})"
            raise LockAcquisitionError(
                f"Another AP session is currently active{holder_desc}. "
                "Wait for it to exit before switching accounts.",
                holder=holder,
            ) from exc

        self._fd = fd
        self._write_holder(
            {
                "pid": os.getpid(),
                "profile": self.profile_name,
                "acquired_at": time.time(),
            }
        )

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            self._write_holder({})
            self._unlock_fd(self._fd)
        except OSError:
            pass
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def read_holder(self) -> dict[str, Any]:
        return self._read_holder()

    def _read_holder(self) -> dict[str, Any]:
        try:
            if self.meta_file.exists():
                raw = self.meta_file.read_text(encoding="utf-8").strip()
                if raw:
                    data = json.loads(raw)
                    return data if isinstance(data, dict) else {}
        except Exception:
            pass
        return {}

    def _write_holder(self, payload: dict[str, Any]) -> None:
        try:
            if payload:
                self.meta_file.write_text(json.dumps(payload), encoding="utf-8")
            else:
                self.meta_file.unlink(missing_ok=True)
        except OSError:
            pass

    @staticmethod
    def _lock_fd(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_fd(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)

    def __enter__(self) -> GlobalAuthLock:
        self.acquire()
        return self

    def __exit__(self, *args: object) -> None:
        self.release()
