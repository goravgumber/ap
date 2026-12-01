"""Account switching and Antigravity launch command."""

from __future__ import annotations

import typer
from rich.console import Console

from ap.core.container import AppContainer
from ap.core.process_manager import ProcessLaunchError
from ap.core.profile_manager import ProfileError
from ap.core.recovery_manager import RecoveryError
from ap.core.session_manager import AgyNotFoundError
from ap.security.credential_store import CredentialStoreUnavailableError
from ap.security.locking import LockAcquisitionError
from ap.terminal.profile_selector import select_profile_interactive
from ap.utils.validation import ValidationError


def cmd_switch(
    container: AppContainer,
    console: Console,
    profile: str | None,
    mode: str | None,
    agy_args: list[str],
) -> None:
    target = profile
    if not target:
        profiles = container.profile_mgr.list_profiles()
        target = select_profile_interactive(profiles, console)
        if not target:
            raise typer.Exit(code=0)

    try:
        summary = container.profile_mgr.get_profile(target)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    acct_label = summary.email or ("authenticated" if summary.authenticated else "login required")
    eff_mode = mode or container.config_mgr.get("default_mode") or "isolated"
    console.print(
        f"[ap.brand]Switching to profile[/] [bold]{summary.name}[/] "
        f"[ap.accent][{acct_label}][/] [ap.muted](mode: {eff_mode})[/]"
    )

    try:
        exit_code = container.session_mgr.launch_profile(
            summary.name,
            args=agy_args,
            mode=eff_mode,
        )
    except LockAcquisitionError as exc:
        console.print(
            "\n[ap.err]Another AP session is currently using the global Antigravity\n"
            "authentication slot.[/]\n\n"
            f"[ap.muted]{exc}[/]\n"
            "Close the other AP session before switching accounts."
        )
        raise typer.Exit(code=1) from exc
    except AgyNotFoundError as exc:
        console.print(
            f"[ap.err]Antigravity CLI not found:[/] {exc}\n"
            "[ap.muted]Run `ap doctor` to inspect executable discovery.[/]"
        )
        raise typer.Exit(code=1) from exc
    except (
        CredentialStoreUnavailableError,
        ProcessLaunchError,
        RecoveryError,
        ValidationError,
        ProfileError,
        RuntimeError,
    ) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    raise typer.Exit(code=exit_code)
