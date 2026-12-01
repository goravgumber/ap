"""Interactive AP dashboard (`ap` with no arguments)."""

from __future__ import annotations

import sys

from prompt_toolkit import prompt
from rich import box
from rich.console import Console
from rich.panel import Panel

from ap.core.container import AppContainer
from ap.terminal.profile_selector import select_profile_interactive
from ap.terminal.tables import build_profiles_table, build_usage_table
from ap.utils.formatting import format_bytes, format_timestamp_short
from ap.utils.validation import ValidationError
from ap.version import __version__


def run_dashboard(container: AppContainer, console: Console, plain: bool = False) -> int:
    """Render the AP dashboard and handle quick actions."""
    while True:
        profiles = container.profile_mgr.list_profiles()
        quotas = {
            p.name: container.quota_mgr.get_quota(p.name, refresh=False, network=False)
            for p in profiles
        }

        table = build_profiles_table(profiles, quotas=quotas, plain=plain)
        header_box = Panel(
            table if profiles else "[ap.muted]No profiles yet. Choose [2] Add Profile to create one.[/]",
            title=f"[ap.brand]AP — ANTIGRAVITY PROFILES[/] [ap.muted]v{__version__}[/]",
            subtitle="[ap.muted]Quick Actions: [1] Switch  [2] Add  [3] Usage  [4] Details  [5] Doctor  [Q] Quit[/]",
            box=box.ASCII if plain else box.ROUNDED,
            padding=(1, 2),
        )
        console.print(header_box)

        if not sys.stdin.isatty():
            return 0

        try:
            choice = prompt("ap> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0

        if choice in ("q", "quit", "exit"):
            return 0

        if choice in ("1", "s", "switch"):
            target = select_profile_interactive(profiles, console)
            if target:
                try:
                    return container.session_mgr.launch_profile(target)
                except Exception as exc:
                    console.print(f"[ap.err]Error:[/] {exc}")
        elif choice in ("2", "a", "add"):
            try:
                raw_name = prompt("New profile name: ").strip()
                created = container.profile_mgr.add_profile(raw_name)
                console.print(f"[ap.ok]Created profile '{created.name}'.[/]")
            except (ValidationError, Exception) as exc:
                console.print(f"[ap.err]Error:[/] {exc}")
        elif choice in ("3", "u", "usage"):
            names = [p.name for p in profiles]
            live_quotas = container.quota_mgr.batch_get_quotas(names, refresh=True)
            console.print(build_usage_table(profiles, live_quotas, plain=plain))
        elif choice in ("4", "i", "info", "details"):
            target = select_profile_interactive(profiles, console, title="Select a profile to inspect:")
            if target:
                p = container.profile_mgr.get_profile(target)
                console.print(
                    f"\n[bold]{p.name}[/]\n"
                    f"  Account:   {p.email or '—'}\n"
                    f"  Auth:      {'saved' if p.authenticated else 'not signed in'}\n"
                    f"  Created:   {format_timestamp_short(p.created_at)}\n"
                    f"  Last used: {format_timestamp_short(p.last_used)}\n"
                    f"  Disk:      {format_bytes(p.disk_bytes)}\n"
                    f"  Path:      {p.home_dir}\n"
                )
        elif choice in ("5", "d", "doctor"):
            from ap.commands.doctor import print_doctor_report

            print_doctor_report(container, console, plain=plain)
        else:
            console.print("[ap.muted]Enter 1-5 or Q to quit.[/]")
