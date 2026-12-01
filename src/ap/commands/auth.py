"""Authentication commands: login, logout, reset-auth."""

from __future__ import annotations

import typer
from rich.console import Console

from ap.core.container import AppContainer
from ap.core.process_manager import ProcessLaunchError
from ap.core.profile_manager import ProfileError
from ap.core.session_manager import AgyNotFoundError
from ap.security.credential_store import CredentialStoreUnavailableError
from ap.security.locking import LockAcquisitionError
from ap.utils.validation import ValidationError


def cmd_login(container: AppContainer, console: Console, profile: str) -> None:
    """Reset any stale auth for `profile` and launch `agy` for a clean sign-in."""
    try:
        summary = container.profile_mgr.get_profile(profile)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if summary.authenticated:
        console.print(
            f"[ap.warn]Profile '{summary.name}' already has saved credentials[/] "
            f"({summary.email or 'unknown email'}). Launching `agy` under this profile..."
        )
    else:
        console.print(
            f"[ap.brand]Starting fresh sign-in for '{summary.name}'[/]\n"
            "[ap.muted]If your browser opens automatically, choose the Google account for this profile.[/]"
        )

    try:
        exit_code = container.session_mgr.launch_profile(summary.name)
    except (
        AgyNotFoundError,
        LockAcquisitionError,
        CredentialStoreUnavailableError,
        ProcessLaunchError,
    ) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
    raise typer.Exit(code=exit_code)


def cmd_reset_auth(container: AppContainer, console: Console, profile: str) -> None:
    """Clear AP-managed credentials for `profile` (never touches unrelated system credentials)."""
    try:
        cleared = container.profile_mgr.reset_auth(profile)
        console.print(
            f"[ap.ok]Cleared authentication for '{profile}'[/] "
            f"[ap.muted]({cleared} item(s) removed). Next `ap switch {profile}` will prompt for login.[/]"
        )
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
