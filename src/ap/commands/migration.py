"""Legacy AGYP migration command (`ap migrate`)."""

from __future__ import annotations

import typer
from rich import box
from rich.console import Console
from rich.table import Table

from ap.core.container import AppContainer


def cmd_migrate(
    container: AppContainer,
    console: Console,
    dry_run: bool,
    yes: bool,
    overwrite: bool,
    plain: bool,
) -> None:
    if not container.migration_mgr.has_legacy_profiles():
        console.print(
            f"[ap.muted]No legacy AGYP profiles found at {container.paths.legacy_agyp_dir}.[/]"
        )
        return

    plan = container.migration_mgr.plan()
    table = Table(
        title="AGYP -> AP Migration Preview" if dry_run else "AGYP -> AP Migration",
        box=box.ASCII if plain else box.ROUNDED,
    )
    table.add_column("Profile", style="bold white")
    table.add_column("Email", style="cyan")
    table.add_column("Token Found")
    table.add_column("Status")

    for item in plan:
        table.add_row(
            item.name,
            item.email or "—",
            "yes" if item.has_keyring_token else "no",
            item.status,
        )
    console.print(table)

    if dry_run:
        console.print(
            f"\n[ap.muted]Dry run complete. Source {container.paths.legacy_agyp_dir} was not modified.[/]"
        )
        return

    if not yes:
        confirmed = typer.confirm(
            f"Copy profiles from {container.paths.legacy_agyp_dir} into AP? "
            "(Original directory will NOT be deleted.)",
            default=False,
        )
        if not confirmed:
            console.print("[ap.muted]Migration cancelled.[/]")
            return

    results = container.migration_mgr.execute(overwrite=overwrite)
    migrated = sum(1 for r in results if r.status == "migrated")
    skipped = sum(1 for r in results if r.status in ("skipped", "invalid_name"))
    console.print(
        f"[ap.ok]Migration complete:[/] {migrated} migrated, {skipped} skipped. "
        f"[ap.muted]Original profiles remain intact at {container.paths.legacy_agyp_dir}.[/]"
    )
