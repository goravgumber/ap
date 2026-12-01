"""Interactive AP dashboard (`ap` with no arguments)."""

from __future__ import annotations

import sys

from prompt_toolkit import prompt
from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import Window
from prompt_toolkit.layout.controls import FormattedTextControl
from rich import box
from rich.console import Console
from rich.panel import Panel

from ap.commands.auth import cmd_login
from ap.commands.config import cmd_config_show
from ap.commands.doctor import print_doctor_report
from ap.commands.profiles import cmd_add, cmd_delete, cmd_duplicate, cmd_info, cmd_rename, cmd_use
from ap.core.container import AppContainer
from ap.terminal.profile_selector import select_profile_interactive
from ap.terminal.tables import build_profiles_table, build_usage_table
from ap.version import __version__

_ACTIONS = [
    ("1", "Switch Account"),
    ("2", "Add Profile"),
    ("3", "Sign In"),
    ("4", "Manage Profiles"),
    ("5", "Usage Overview"),
    ("6", "Diagnostics"),
    ("7", "Settings"),
    ("Q", "Quit"),
]


def _select_action_interactive() -> str:
    idx = 0
    chosen = ["Q"]
    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _up(event: object) -> None:
        nonlocal idx
        idx = (idx - 1) % len(_ACTIONS)

    @kb.add("down")
    @kb.add("j")
    def _down(event: object) -> None:
        nonlocal idx
        idx = (idx + 1) % len(_ACTIONS)

    @kb.add("enter")
    def _enter(event: object) -> None:
        chosen[0] = _ACTIONS[idx][0]
        event.app.exit()  # type: ignore[attr-defined]

    for key_char, _ in _ACTIONS:
        @kb.add(key_char.lower())
        def _shortcut(event: object, val: str = key_char) -> None:
            chosen[0] = val
            event.app.exit()  # type: ignore[attr-defined]

    @kb.add("escape")
    @kb.add("c-c")
    def _quit(event: object) -> None:
        chosen[0] = "Q"
        event.app.exit()  # type: ignore[attr-defined]

    def _render() -> list[tuple[str, str]]:
        lines: list[tuple[str, str]] = [
            ("bold cyan", " Quick Actions (Up/Down + Enter, or press 1-7 / Q):\n\n"),
        ]
        for i, (key_char, label) in enumerate(_ACTIONS):
            pointer = " > " if i == idx else "   "
            style = "bold green" if i == idx else ""
            lines.append((style, f"{pointer}[{key_char}] {label}\n"))
        return lines

    app: Application[None] = Application(
        layout=Layout(Window(content=FormattedTextControl(_render))),
        key_bindings=kb,
        full_screen=False,
    )
    app.run()
    return chosen[0]


def _manage_profiles_menu(container: AppContainer, console: Console) -> None:
    console.print(
        "\n[ap.brand]Manage Profiles[/]\n"
        "  [1] Profile Details (info)\n"
        "  [2] Rename Profile\n"
        "  [3] Duplicate Profile\n"
        "  [4] Set Active Profile (use)\n"
        "  [5] Delete Profile\n"
        "  [B] Back\n"
    )
    try:
        sub = prompt("manage> ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return

    if sub == "1":
        cmd_info(container, console, profile=None, as_json=False)
    elif sub == "2":
        cmd_rename(container, console, old_name=None, new_name=None)
    elif sub == "3":
        cmd_duplicate(container, console, src_name=None, dst_name=None)
    elif sub == "4":
        cmd_use(container, console, profile=None)
    elif sub == "5":
        cmd_delete(container, console, profile=None, yes=False)


def run_dashboard(container: AppContainer, console: Console, plain: bool = False) -> int:
    """Render the AP dashboard and handle quick actions."""
    while True:
        profiles = container.profile_mgr.list_profiles()
        quotas = {
            p.name: container.quota_mgr.get_quota(p.name, refresh=False, network=False)
            for p in profiles
        }
        selected = container.config_mgr.get_selected_profile() or "none"
        connected = sum(1 for p in profiles if p.authenticated)

        table = build_profiles_table(profiles, quotas=quotas, plain=plain)
        summary_line = (
            f"[bold]Selected:[/] [ap.accent]{selected}[/]   "
            f"[bold]Profiles:[/] {len(profiles)} ({connected} connected)\n"
        )
        console.print(
            Panel(
                table if profiles else "[ap.muted]No profiles yet. Choose [2] Add Profile to create one.[/]",
                title=f"[ap.brand]AP — ANTIGRAVITY PROFILES[/] [ap.muted]v{__version__}[/]",
                subtitle=summary_line.strip(),
                box=box.ASCII if plain else box.ROUNDED,
                padding=(1, 2),
            )
        )

        if not sys.stdin.isatty():
            return 0

        choice = _select_action_interactive()
        if choice == "Q":
            return 0

        if choice == "1":
            target = select_profile_interactive(profiles, console)
            if target:
                try:
                    return container.session_mgr.launch_profile(target)
                except Exception as exc:
                    console.print(f"[ap.err]Error:[/] {exc}")
        elif choice == "2":
            cmd_add(container, console, profile=None, plain=plain)
        elif choice == "3":
            cmd_login(container, console, profile=None, plain=plain)
        elif choice == "4":
            _manage_profiles_menu(container, console)
        elif choice == "5":
            names = [p.name for p in profiles]
            live_quotas = container.quota_mgr.batch_get_quotas(names, refresh=True)
            console.print(build_usage_table(profiles, live_quotas, plain=plain))
        elif choice == "6":
            print_doctor_report(container, console, plain=plain)
        elif choice == "7":
            cmd_config_show(container, console, as_json=False)
