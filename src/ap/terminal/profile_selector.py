"""Cross-platform interactive profile selector using `prompt_toolkit`."""

from __future__ import annotations

import sys

from prompt_toolkit.application import Application
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Layout
from prompt_toolkit.layout.containers import Window
from prompt_toolkit.layout.controls import FormattedTextControl
from rich.console import Console

from ap.core.profile_manager import ProfileSummary


def select_profile_interactive(
    profiles: list[ProfileSummary],
    console: Console,
    title: str = "Select a profile to switch to:",
) -> str | None:
    """Interactive arrow-key / Enter selector that works on Windows, Linux, and macOS."""
    if not profiles:
        console.print("[ap.warn]No profiles found. Create one with `ap add <name>`.[/]")
        return None

    if not sys.stdin.isatty():
        console.print("[ap.err]Interactive selection requires a TTY. Pass a profile name: `ap switch <name>`.[/]")
        return None

    idx = 0
    for i, p in enumerate(profiles):
        if p.is_selected:
            idx = i
            break

    chosen: list[str | None] = [None]
    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _up(event: object) -> None:
        nonlocal idx
        idx = (idx - 1) % len(profiles)

    @kb.add("down")
    @kb.add("j")
    def _down(event: object) -> None:
        nonlocal idx
        idx = (idx + 1) % len(profiles)

    @kb.add("enter")
    def _enter(event: object) -> None:
        chosen[0] = profiles[idx].name
        event.app.exit()  # type: ignore[attr-defined]

    @kb.add("escape")
    @kb.add("q")
    @kb.add("c-c")
    def _cancel(event: object) -> None:
        chosen[0] = None
        event.app.exit()  # type: ignore[attr-defined]

    def _render() -> list[tuple[str, str]]:
        lines: list[tuple[str, str]] = [
            ("bold cyan", f" {title}\n"),
            ("dim", " Use Up/Down (or j/k) to move, Enter to select, Esc/q to cancel\n\n"),
        ]
        for i, p in enumerate(profiles):
            pointer = " > " if i == idx else "   "
            style = "bold green" if i == idx else ""
            acct = p.email or ("authenticated" if p.authenticated else "not signed in")
            active_tag = " [active]" if p.is_selected else ""
            lines.append((style, f"{pointer}{p.name:<14} {acct}{active_tag}\n"))
        return lines

    app: Application[None] = Application(
        layout=Layout(Window(content=FormattedTextControl(_render))),
        key_bindings=kb,
        full_screen=False,
    )
    app.run()
    return chosen[0]
