"""Profile management commands: list, status, info, add, rename, duplicate, delete, use."""

from __future__ import annotations

import json

import typer
from rich.console import Console

from ap.core.container import AppContainer
from ap.core.profile_manager import ProfileError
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

    console.print(build_profiles_table(profiles, quotas=quotas, plain=plain))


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


def cmd_info(container: AppContainer, console: Console, profile: str, as_json: bool) -> None:
    try:
        p = container.profile_mgr.get_profile(profile)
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
    console.print(f"  Auth status:   {'authenticated' if p.authenticated else 'not signed in'}")
    console.print(f"  Selected:      {'yes' if p.is_selected else 'no'}")
    console.print(f"  Usage status:  {q.status} ({q.summary_pct_str}, {q.source})")
    console.print(f"  Created:       {format_timestamp_short(p.created_at)}")
    console.print(f"  Last used:     {format_timestamp_short(p.last_used)}")
    console.print(f"  Disk usage:    {format_bytes(p.disk_bytes)}")
    console.print(f"  Home path:     {p.home_dir}\n")


def cmd_add(container: AppContainer, console: Console, profile: str) -> None:
    try:
        created = container.profile_mgr.add_profile(profile)
        console.print(f"[ap.ok]Created profile '{created.name}'.[/]")
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_rename(container: AppContainer, console: Console, old_name: str, new_name: str) -> None:
    try:
        renamed = container.profile_mgr.rename_profile(old_name, new_name)
        console.print(f"[ap.ok]Renamed '{old_name}' -> '{renamed.name}'.[/]")
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_duplicate(container: AppContainer, console: Console, src_name: str, dst_name: str) -> None:
    try:
        cloned, stripped = container.profile_mgr.duplicate_profile(src_name, dst_name)
        console.print(
            f"[ap.ok]Duplicated '{src_name}' -> '{cloned.name}'[/] "
            f"[ap.muted](stripped {stripped} auth item(s); sign in separately on first use).[/]"
        )
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_delete(container: AppContainer, console: Console, profile: str, yes: bool) -> None:
    try:
        container.profile_mgr.get_profile(profile)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not yes:
        confirmed = typer.confirm(f"Permanently delete profile '{profile}' and its AP credentials?", default=False)
        if not confirmed:
            console.print("[ap.muted]Cancelled.[/]")
            return

    try:
        container.profile_mgr.delete_profile(profile)
        console.print(f"[ap.ok]Deleted profile '{profile}'.[/]")
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_use(container: AppContainer, console: Console, profile: str) -> None:
    try:
        p = container.profile_mgr.get_profile(profile)
        container.config_mgr.set_selected_profile(p.name)
        console.print(
            f"[ap.ok]Active profile set to '{p.name}'.[/] "
            f"[ap.muted]Run `ap switch {p.name}` to launch Antigravity.[/]"
        )
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
