"""Usage and quota commands (`ap usage`, `ap quota`, `ap limits`)."""

from __future__ import annotations

import json

import typer
from rich.console import Console

from ap.core.container import AppContainer
from ap.core.profile_manager import ProfileError
from ap.terminal.tables import build_models_usage_table, build_usage_table
from ap.utils.validation import ValidationError


def cmd_usage(
    container: AppContainer,
    console: Console,
    profile: str | None,
    show_all: bool,
    refresh: bool,
    cached: bool,
    models: bool,
    plain: bool,
    as_json: bool,
) -> None:
    if refresh and cached:
        console.print("[ap.err]Error:[/] `--refresh` and `--cached` cannot be used together.")
        raise typer.Exit(code=1)

    try:
        if profile and not show_all:
            profiles = [container.profile_mgr.get_profile(profile)]
        else:
            profiles = container.profile_mgr.list_profiles()
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if not profiles:
        if as_json:
            typer.echo("[]")
        else:
            console.print("[ap.muted]No profiles found. Create one with `ap add <name>`.[/]")
        return

    names = [p.name for p in profiles]
    quotas = container.quota_mgr.batch_get_quotas(
        names,
        refresh=refresh,
        network=not cached,
    )

    if as_json:
        typer.echo(json.dumps([quotas[n].to_dict() for n in names], indent=2))
        return

    if models:
        console.print(build_models_usage_table(profiles, quotas, plain=plain))
    else:
        console.print(build_usage_table(profiles, quotas, plain=plain))
        console.print(
            "[ap.muted]Summary shows lowest remaining % per family/window. "
            "Use `--models` for per-model breakdown.[/]"
        )
