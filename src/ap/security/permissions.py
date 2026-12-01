"""Filesystem permissions, atomic writes, and Windows-safe file operations."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any


class FileOperationError(OSError):
    """Raised when a file operation fails (e.g. locked by a running process)."""


def restrict_file_permissions(path: Path) -> None:
    """Restrict file access to the current user only."""
    if not path.exists():
        return
    if os.name != "nt":
        os.chmod(path, 0o600)
        return
    user = os.environ.get("USERNAME")
    if not user:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(F)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            shell=False,
        )
    except OSError:
        pass


def restrict_dir_permissions(path: Path) -> None:
    """Restrict directory access to the current user only."""
    if not path.exists():
        return
    if os.name != "nt":
        os.chmod(path, 0o700)
        return
    user = os.environ.get("USERNAME")
    if not user:
        return
    try:
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            shell=False,
        )
    except OSError:
        pass


def check_dir_permissions(path: Path) -> tuple[bool, str]:
    """Check whether `path` exists and has reasonable user-only permissions."""
    if not path.exists():
        return False, "Directory does not exist"
    if os.name != "nt":
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            return False, f"Permissions {oct(mode)} are too open (expected 0o700)"
        return True, f"OK ({oct(mode)})"
    return True, "OK (Windows user directory)"


def atomic_write_text(path: Path, content: str, restrict: bool = False) -> None:
    """Atomically write UTF-8 text via temp file + `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".ap_tmp_", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        if restrict:
            restrict_file_permissions(tmp_path)
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any, restrict: bool = False) -> None:
    """Atomically write JSON with indentation."""
    atomic_write_text(
        path,
        json.dumps(data, indent=2, default=str) + "\n",
        restrict=restrict,
    )


def safe_rmtree(path: Path, retries: int = 4, delay: float = 0.2) -> None:
    """Remove a directory tree, retrying briefly on Windows file-lock delays."""
    if not path.exists():
        return
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            shutil.rmtree(path)
            return
        except PermissionError as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
        except OSError as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
    raise FileOperationError(
        f"Could not remove '{path}' because files may be in use by a running process: {last_err}"
    ) from last_err


def safe_rename(src: Path, dst: Path, retries: int = 4, delay: float = 0.2) -> None:
    """Rename a file or directory, retrying briefly on Windows file-lock delays."""
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            src.rename(dst)
            return
        except PermissionError as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
        except OSError as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
    raise FileOperationError(
        f"Could not rename '{src}' to '{dst}' (a file may be locked by another process): {last_err}"
    ) from last_err
