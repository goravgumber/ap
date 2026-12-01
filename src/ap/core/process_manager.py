"""Cross-platform Antigravity (`agy`) child process runner with Windows Job Object support."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import signal
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path


class ProcessLaunchError(RuntimeError):
    """Raised when `agy` cannot be launched."""


class _Win32JobObject:
    """Assigns child processes to a Win32 Job Object with KILL_ON_JOB_CLOSE."""

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
    JobObjectExtendedLimitInformation = 9

    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wt.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wt.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wt.DWORD),
            ("SchedulingClass", wt.DWORD),
        ]

    class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        pass

    _JOBOBJECT_EXTENDED_LIMIT_INFORMATION._fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]

    def __init__(self) -> None:
        self._handle: int | None = None

    def attach(self, process_handle: int) -> None:
        if sys.platform != "win32":
            return
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
            k32.CreateJobObjectW.restype = wt.HANDLE
            k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
            k32.SetInformationJobObject.restype = wt.BOOL
            k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
            k32.AssignProcessToJobObject.restype = wt.BOOL

            job = k32.CreateJobObjectW(None, None)
            if not job:
                return
            info = self._JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ok = k32.SetInformationJobObject(
                job,
                self.JobObjectExtendedLimitInformation,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if not ok or not k32.AssignProcessToJobObject(job, process_handle):
                k32.CloseHandle(job)
                return
            self._handle = job
        except Exception:
            self._handle = None

    def close(self) -> None:
        if self._handle and sys.platform == "win32":
            try:
                ctypes.WinDLL("kernel32", use_last_error=True).CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


class ProcessManager:
    """Runs the target executable directly with `shell=False` and preserves `cwd`."""

    def run(
        self,
        executable: Path,
        args: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        on_spawn: Callable[[int], None] | None = None,
    ) -> int:
        cmd = [str(executable), *args]
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                env=dict(env),
                shell=False,
            )
        except OSError as exc:
            raise ProcessLaunchError(f"Failed to launch '{executable}': {exc}") from exc

        job = _Win32JobObject()
        if sys.platform == "win32" and hasattr(proc, "_handle") and proc._handle:
            job.attach(int(proc._handle))

        if on_spawn is not None:
            on_spawn(proc.pid)

        def _forward_sigint(signum: int, frame: object) -> None:
            if proc.poll() is None:
                try:
                    proc.send_signal(signum)
                except Exception:
                    pass

        old_sigint = signal.getsignal(signal.SIGINT)
        try:
            signal.signal(signal.SIGINT, _forward_sigint)
        except (ValueError, OSError):
            old_sigint = None

        try:
            return proc.wait()
        finally:
            job.close()
            if old_sigint is not None:
                try:
                    signal.signal(signal.SIGINT, old_sigint)
                except (ValueError, OSError):
                    pass
