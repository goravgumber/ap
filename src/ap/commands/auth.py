"""Authentication commands: login, logout, reset-auth."""

from __future__ import annotations

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel

from ap.core.container import AppContainer
from ap.core.process_manager import ProcessLaunchError
from ap.core.profile_manager import ProfileError
from ap.core.recovery_manager import RecoveryError
from ap.core.session_manager import AgyNotFoundError
from ap.security.credential_store import CredentialStoreUnavailableError
from ap.security.locking import LockAcquisitionError
from ap.terminal.profile_selector import select_profile_interactive
from ap.utils.validation import ValidationError


def cmd_login(
    container: AppContainer,
    console: Console,
    profile: str | None,
    expected_email: str | None = None,
    force: bool = False,
    plain: bool = False,
) -> None:
    """Run an isolated OAuth sign-in flow and bind the verified Google account."""
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(
            profiles,
            console,
            title="Select a profile to sign in:",
        )
        if not target:
            raise typer.Exit(code=0)

    try:
        summary = container.profile_mgr.get_profile(target)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    status_label = (
        f"Connected ({summary.email or 'verified'})"
        if summary.authenticated
        else "Not authenticated"
    )
    panel = Panel(
        f"[bold]Profile:[/] {summary.name}\n"
        f"[bold]Status:[/]  {status_label}\n\n"
        "Let's connect your Google account.\n"
        "Your browser will open for sign-in.\n"
        "Select the Google account you want to associate with this profile.",
        title="[ap.brand]AP · ACCOUNT SIGN-IN[/]",
        box=box.ASCII if plain else box.ROUNDED,
        padding=(1, 2),
    )
    console.print(panel)

    def _on_step(step_id: str, status: str, detail: str) -> None:
        icon = {"done": "[ap.ok]✓[/]", "active": "[ap.accent]●[/]", "pending": "[ap.muted]○[/]"}.get(
            status, "·"
        )
        console.print(f"  {icon} {detail}")

    try:
        result = container.session_mgr.login_profile(
            summary.name,
            expected_email=expected_email,
            force=force,
            on_step=_on_step,
        )
    except LockAcquisitionError as exc:
        console.print(
            "\n[ap.err]Another AP session is currently using the global Antigravity\n"
            "authentication slot.[/]\n\n"
            f"[ap.muted]{exc}[/]\n"
            "Close the other AP session before signing in."
        )
        raise typer.Exit(code=1) from exc
    except (
        AgyNotFoundError,
        CredentialStoreUnavailableError,
        ProcessLaunchError,
        RecoveryError,
        ValidationError,
        ProfileError,
    ) as exc:
        console.print(f"\n[ap.err]Sign-in failed:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not result.verified:
        console.print(
            Panel(
                f"[bold]Profile:[/]        {result.profile}\n"
                f"[bold]Authentication:[/] [ap.err]Not verified[/]\n"
                f"[bold]Reason:[/]         {result.error or 'Unknown error'}\n\n"
                f"To retry: [bold]ap login {result.profile}[/]\n"
                f"To clear stale binding: [bold]ap reset-auth {result.profile}[/]",
                title="[ap.err]AP — Sign-in incomplete[/]",
                box=box.ASCII if plain else box.ROUNDED,
                padding=(1, 2),
            )
        )
        raise typer.Exit(code=1)

    if not result.browser_isolated and result.browser_warning:
        console.print(f"\n[ap.warn]Warning:[/] {result.browser_warning}")

    console.print(
        Panel(
            f"[bold]Profile:[/]           {result.profile}\n"
            f"[bold]Authentication:[/]    [ap.ok]Completed[/]\n"
            f"[bold]Google account:[/]    [ap.accent]{result.email}[/]\n"
            f"[bold]Identity source:[/]   OAuth token claim ({result.identity_source}, unverified offline)\n"
            f"[bold]Profile ownership:[/] [ap.ok]Bound to {result.email}[/]\n\n"
            f"Your [bold]{result.profile}[/] profile is ready.",
            title="[ap.ok]AP — Account binding complete[/]",
            box=box.ASCII if plain else box.ROUNDED,
            padding=(1, 2),
        )
    )


def cmd_reset_auth(
    container: AppContainer,
    console: Console,
    profile: str | None,
) -> None:
    """Clear AP-managed credentials for `profile` (never touches unrelated system credentials)."""
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(
            profiles,
            console,
            title="Select a profile to reset authentication:",
        )
        if not target:
            raise typer.Exit(code=0)

    try:
        cleared = container.profile_mgr.reset_auth(target)
        console.print(
            f"[ap.ok]Cleared authentication for '{target}'[/] "
            f"[ap.muted]({cleared} item(s) removed). Run `ap login {target}` to sign in again.[/]"
        )
    except (ValidationError, ProfileError, OSError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
