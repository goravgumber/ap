"""Cross-platform Antigravity (`agy`) child process runner (no shell=True, no Bash)."""

from __future__ import annotations

import signal
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path


class ProcessLaunchError(RuntimeError):
    """Raised when `agy` cannot be launched."""


class ProcessManager:
    """Runs the target executable directly with `shell=False` and preserves `cwd`."""

    def run(
        self,
        executable: Path,
        args: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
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
            if old_sigint is not None:
                try:
                    signal.signal(signal.SIGINT, old_sigint)
                except (ValueError, OSError):
                    pass
