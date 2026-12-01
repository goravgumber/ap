"""Profile management commands: list, status, info, add, rename, duplicate, delete, use."""

from __future__ import annotations

import json
import sys

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel

from ap.commands.auth import cmd_login
from ap.core.container import AppContainer
from ap.core.profile_manager import ProfileError
from ap.terminal.profile_selector import select_profile_interactive
from ap.terminal.tables import build_profiles_table
from ap.utils.formatting import format_bytes, format_timestamp_short
from ap.utils.validation import ValidationError


def cmd_list(container: AppContainer, console: Console, plain: bool, as_json: bool) -> None:
    profiles = container.profile_mgr.list_profiles()
    quotas = {
        p.name: container.quota_mgr.get_quota(p.name, refresh=False, network=False)
        for p in profiles
    }
    if as_json:
        payload = [
            {
                "name": p.name,
                "email": p.email,
                "authenticated": p.authenticated,
                "selected": p.is_selected,
                "created_at": p.created_at,
                "last_used": p.last_used,
                "disk_bytes": p.disk_bytes,
                "quota": quotas[p.name].to_dict(),
            }
            for p in profiles
        ]
        typer.echo(json.dumps(payload, indent=2))
        return

    if not profiles:
        console.print("[ap.muted]No profiles yet. Create one with `ap add <name>`.[/]")
        return

    console.print("\n[ap.brand]AP — Your Profiles[/]\n")
    console.print(build_profiles_table(profiles, quotas=quotas, plain=plain))
    connected = sum(1 for p in profiles if p.authenticated)
    awaiting = len(profiles) - connected
    console.print(
        f"\n[ap.muted]{len(profiles)} profile(s) · {connected} connected · {awaiting} awaiting sign-in[/]\n"
    )


def cmd_status(container: AppContainer, console: Console, as_json: bool) -> None:
    selected = container.config_mgr.get_selected_profile()
    tx = container.recovery_mgr.read_active_transaction()
    running_tx = False
    if tx and tx.get("pid"):
        running_tx = container.platform.is_pid_running(int(tx["pid"]))

    if as_json:
        typer.echo(
            json.dumps(
                {
                    "selected_profile": selected,
                    "active_session": tx if running_tx else None,
                    "credential_backend": container.cred_store.backend_name(),
                },
                indent=2,
            )
        )
        return

    console.print(f"[bold]Selected profile:[/] {selected or '—'}")
    if tx and running_tx:
        console.print(
            f"[ap.ok]Active session:[/]   profile='{tx.get('profile')}' "
            f"(mode={tx.get('mode')}, PID={tx.get('pid')})"
        )
    else:
        console.print("[ap.muted]Active session:[/]   none")
    console.print(f"[bold]Credential store:[/] {container.cred_store.backend_name()}")


def cmd_info(container: AppContainer, console: Console, profile: str | None, as_json: bool) -> None:
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(profiles, console, title="Select a profile to inspect:")
        if not target:
            raise typer.Exit(code=0)

    try:
        p = container.profile_mgr.get_profile(target)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    q = container.quota_mgr.get_quota(p.name, refresh=False, network=False)
    if as_json:
        typer.echo(
            json.dumps(
                {
                    "name": p.name,
                    "email": p.email,
                    "authenticated": p.authenticated,
                    "selected": p.is_selected,
                    "created_at": p.created_at,
                    "last_used": p.last_used,
                    "disk_bytes": p.disk_bytes,
                    "home_dir": str(p.home_dir),
                    "quota": q.to_dict(),
                },
                indent=2,
            )
        )
        return

    console.print(f"\n[ap.brand]Profile: {p.name}[/]")
    console.print(f"  Account:       {p.email or '—'}")
    console.print(f"  Auth status:   {'Connected' if p.authenticated else 'Not connected'}")
    console.print(f"  Selected:      {'yes' if p.is_selected else 'no'}")
    console.print(f"  Usage status:  {q.status} ({q.summary_pct_str}, {q.source})")
    console.print(f"  Created:       {format_timestamp_short(p.created_at)}")
    console.print(f"  Last used:     {format_timestamp_short(p.last_used)}")
    console.print(f"  Disk usage:    {format_bytes(p.disk_bytes)}")
    console.print(f"  Home path:     {p.home_dir}\n")


def cmd_add(
    container: AppContainer,
    console: Console,
    profile: str | None,
    plain: bool = False,
) -> None:
    interactive = profile is None and sys.stdin.isatty()
    if profile is None and not sys.stdin.isatty():
        console.print("[ap.err]Error:[/] Profile name is required in non-interactive mode: `ap add <name>`.")
        raise typer.Exit(code=1)

    while True:
        name = profile
        if name is None:
            console.print(
                Panel(
                    "Let's create a new Antigravity profile.",
                    title="[ap.brand]CREATE PROFILE[/]",
                    box=box.ASCII if plain else box.ROUNDED,
                    padding=(1, 2),
                )
            )
            try:
                name = typer.prompt("Profile name").strip()
            except (typer.Abort, EOFError, KeyboardInterrupt):
                console.print("[ap.muted]Cancelled.[/]")
                return

        try:
            created = container.profile_mgr.add_profile(name)
        except (ValidationError, ProfileError) as exc:
            console.print(f"[ap.err]Error:[/] {exc}")
            if not interactive:
                raise typer.Exit(code=1) from exc
            profile = None
            continue

        console.print(
            f"\n[ap.ok]Created profile '{created.name}'[/] "
            "[ap.muted](status: Not connected)[/]"
        )

        if not interactive:
            console.print(f"[ap.muted]Next: run `ap login {created.name}` to authenticate.[/]")
            return

        console.print(
            "\nWhat would you like to do next?\n\n"
            "  [bold][1][/] Create and sign in\n"
            "  [bold][2][/] Create and add another profile\n"
            "  [bold][3][/] Create profile only\n"
            "  [bold][4][/] Done\n"
        )
        try:
            choice = typer.prompt("Select option", default="3").strip()
        except (typer.Abort, EOFError, KeyboardInterrupt):
            return

        if choice == "1":
            cmd_login(container, console, profile=created.name, plain=plain)
            return
        if choice == "2":
            profile = None
            continue
        return


def cmd_rename(
    container: AppContainer,
    console: Console,
    old_name: str | None,
    new_name: str | None,
) -> None:
    src = old_name
    if not src:
        profiles = container.profile_mgr.list_profiles()
        src = select_profile_interactive(profiles, console, title="Select a profile to rename:")
        if not src:
            raise typer.Exit(code=0)

    dst = new_name
    if not dst:
        if not sys.stdin.isatty():
            console.print("[ap.err]Error:[/] New profile name is required: `ap rename <old> <new>`.")
            raise typer.Exit(code=1)
        try:
            dst = typer.prompt(f"New name for '{src}'").strip()
        except (typer.Abort, EOFError, KeyboardInterrupt):
            console.print("[ap.muted]Cancelled.[/]")
            return

    try:
        renamed = container.profile_mgr.rename_profile(src, dst)
        console.print(f"[ap.ok]Renamed '{src}' -> '{renamed.name}'.[/]")
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_duplicate(
    container: AppContainer,
    console: Console,
    src_name: str | None,
    dst_name: str | None,
) -> None:
    src = src_name
    if not src:
        profiles = container.profile_mgr.list_profiles()
        src = select_profile_interactive(profiles, console, title="Select a profile to duplicate:")
        if not src:
            raise typer.Exit(code=0)

    dst = dst_name
    if not dst:
        if not sys.stdin.isatty():
            console.print("[ap.err]Error:[/] Destination profile name is required: `ap duplicate <src> <dst>`.")
            raise typer.Exit(code=1)
        try:
            dst = typer.prompt(f"New profile name cloned from '{src}'").strip()
        except (typer.Abort, EOFError, KeyboardInterrupt):
            console.print("[ap.muted]Cancelled.[/]")
            return

    try:
        cloned, stripped = container.profile_mgr.duplicate_profile(src, dst)
        console.print(
            f"[ap.ok]Duplicated '{src}' -> '{cloned.name}'[/]\n"
            f"[ap.muted]Authentication credentials were NOT copied ({stripped} item(s) stripped). "
            f"Run `ap login {cloned.name}` to connect an account.[/]"
        )
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_delete(
    container: AppContainer,
    console: Console,
    profile: str | None,
    yes: bool,
) -> None:
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(profiles, console, title="Select a profile to delete:")
        if not target:
            raise typer.Exit(code=0)

    try:
        container.profile_mgr.get_profile(target)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not yes:
        confirmed = typer.confirm(
            f"Permanently delete profile '{target}' and its AP credentials?",
            default=False,
        )
        if not confirmed:
            console.print("[ap.muted]Cancelled.[/]")
            return

    try:
        container.profile_mgr.delete_profile(target)
        console.print(f"[ap.ok]Deleted profile '{target}'.[/]")
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_use(container: AppContainer, console: Console, profile: str | None) -> None:
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(profiles, console, title="Select active profile:")
        if not target:
            raise typer.Exit(code=0)

    try:
        p = container.profile_mgr.get_profile(target)
        container.config_mgr.set_selected_profile(p.name)
        console.print(
            f"[ap.ok]Active profile set to '{p.name}'.[/] "
            f"[ap.muted]Run `ap switch {p.name}` to launch Antigravity.[/]"
        )
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
