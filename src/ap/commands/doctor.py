"""Diagnostics command (`ap doctor`) — never discloses secrets."""

from __future__ import annotations

import json
import platform as py_platform
import sys

import typer
from rich import box
from rich.console import Console
from rich.table import Table

from ap.core.container import AppContainer
from ap.security.permissions import check_dir_permissions
from ap.version import __version__


def collect_doctor_checks(container: AppContainer) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    checks.append(
        {
            "check": "Operating System",
            "status": "OK",
            "detail": f"{py_platform.system()} {py_platform.release()} ({container.platform.name})",
        }
    )
    checks.append(
        {
            "check": "Python Version",
            "status": "OK" if sys.version_info >= (3, 10) else "WARN",
            "detail": sys.version.split()[0],
        }
    )
    checks.append(
        {
            "check": "AP Version",
            "status": "OK",
            "detail": f"v{__version__} (data: {container.paths.data_dir})",
        }
    )

    custom_agy = container.config_mgr.get("agy_path")
    agy_exe = container.platform.resolve_agy_executable(custom_path=custom_agy)
    checks.append(
        {
            "check": "Antigravity CLI (agy)",
            "status": "OK" if agy_exe else "FAIL",
            "detail": str(agy_exe) if agy_exe else "Not found in PATH, AP_AGY_PATH, or standard locations",
        }
    )

    cred_ok = container.cred_store.is_available()
    checks.append(
        {
            "check": "Credential Store",
            "status": "OK" if cred_ok else "FAIL",
            "detail": container.cred_store.backend_name() if cred_ok else "No secure OS credential backend available",
        }
    )

    if container.paths.profiles_dir.exists():
        perm_ok, perm_msg = check_dir_permissions(container.paths.profiles_dir)
        checks.append(
            {
                "check": "Profiles Directory",
                "status": "OK" if perm_ok else "WARN",
                "detail": f"{container.paths.profiles_dir} ({perm_msg})",
            }
        )
    else:
        checks.append(
            {
                "check": "Profiles Directory",
                "status": "OK",
                "detail": f"{container.paths.profiles_dir} (will be created on first profile)",
            }
        )

    profiles = container.profile_mgr.list_profiles()
    unauth = [p.name for p in profiles if not p.authenticated]
    checks.append(
        {
            "check": "Profiles Integrity",
            "status": "OK" if profiles else "INFO",
            "detail": f"{len(profiles)} profile(s); {len(unauth)} awaiting login" if profiles else "No profiles created yet",
        }
    )

    tx = container.recovery_mgr.read_active_transaction()
    if tx:
        pid = int(tx.get("pid") or 0)
        alive = container.platform.is_pid_running(pid) if pid else False
        checks.append(
            {
                "check": "Active Session / Lock",
                "status": "INFO" if alive else "WARN",
                "detail": (
                    f"Active session: profile='{tx.get('profile')}', PID={pid}"
                    if alive
                    else f"Stale interrupted transaction for '{tx.get('profile')}' (will auto-recover)"
                ),
            }
        )
    else:
        checks.append(
            {
                "check": "Active Session / Lock",
                "status": "OK",
                "detail": "No active locks or pending transactions",
            }
        )

    checks.append(
        {
            "check": "Terminal Capabilities",
            "status": "OK",
            "detail": f"tty={sys.stdin.isatty()}, encoding={sys.stdout.encoding or 'unknown'}",
        }
    )

    legacy_has = container.migration_mgr.has_legacy_profiles()
    checks.append(
        {
            "check": "Legacy AGYP Migration",
            "status": "INFO" if legacy_has else "OK",
            "detail": (
                f"Legacy profiles detected at {container.paths.legacy_agyp_dir} (run `ap migrate --dry-run`)"
                if legacy_has
                else "No legacy agyp-profiles directory found"
            ),
        }
    )

    return checks


def print_doctor_report(
    container: AppContainer,
    console: Console,
    plain: bool = False,
    as_json: bool = False,
) -> None:
    checks = collect_doctor_checks(container)
    if as_json:
        typer.echo(json.dumps(checks, indent=2))
        return

    table = Table(
        title="AP Diagnostics",
        box=box.ASCII if plain else box.ROUNDED,
        show_header=True,
        header_style="bold white",
    )
    table.add_column("Check", style="bold white", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Detail")

    style_map = {
        "OK": "ap.ok",
        "INFO": "ap.accent",
        "WARN": "ap.warn",
        "FAIL": "ap.err",
    }
    for row in checks:
        st = row["status"]
        table.add_row(row["check"], f"[{style_map.get(st, 'white')}]{st}[/]", row["detail"])

    console.print(table)
