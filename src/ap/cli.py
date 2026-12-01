"""Main Typer CLI entry point for AP (Antigravity Profiles)."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from ap.commands.auth import cmd_login, cmd_reset_auth
from ap.commands.backup import cmd_backup, cmd_restore
from ap.commands.config import cmd_config_get, cmd_config_set, cmd_config_show, cmd_logs, cmd_where
from ap.commands.doctor import print_doctor_report
from ap.commands.migration import cmd_migrate
from ap.commands.profiles import (
    cmd_add,
    cmd_delete,
    cmd_duplicate,
    cmd_info,
    cmd_list,
    cmd_rename,
    cmd_status,
    cmd_use,
)
from ap.commands.switch import cmd_switch
from ap.commands.usage import cmd_usage
from ap.core.container import AppContainer, build_container
from ap.terminal.dashboard import run_dashboard
from ap.terminal.theme import create_console
from ap.version import FULL_NAME, __version__

app = typer.Typer(
    name="ap",
    help=f"AP ({FULL_NAME}) — Cross-platform multi-account manager for Antigravity CLI (agy).",
    no_args_is_help=False,
    add_completion=True,
)
config_app = typer.Typer(help="Inspect and update AP configuration.")
app.add_typer(config_app, name="config")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"ap v{__version__} ({FULL_NAME})")
        raise typer.Exit()


def _get_ctx(ctx: typer.Context) -> tuple[AppContainer, Console, bool, bool]:
    obj = ctx.obj
    return obj["container"], obj["console"], obj["plain"], obj["json"]


@app.callback(invoke_without_command=True)
def root_callback(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-v",
        callback=_version_callback,
        is_eager=True,
        help="Show AP version and exit.",
    ),
    plain: bool = typer.Option(False, "--plain", help="Use ASCII-only plain output."),
    no_color: bool = typer.Option(False, "--no-color", help="Disable ANSI color output."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output where supported."),
) -> None:
    console = create_console(no_color=no_color, plain=plain)
    container = build_container()
    container.recovery_mgr.recover_if_interrupted()
    ctx.obj = {
        "container": container,
        "console": console,
        "plain": plain,
        "json": as_json,
    }
    if ctx.invoked_subcommand is None:
        code = run_dashboard(container, console, plain=plain)
        raise typer.Exit(code=code)


@app.command("list")
def list_cmd(
    ctx: typer.Context,
    refresh_usage: bool = typer.Option(
        False,
        "--refresh-usage",
        "-r",
        help="Fetch live usage for all profiles before rendering.",
    ),
) -> None:
    """List all Antigravity profiles (cache-only by default)."""
    container, console, plain, as_json = _get_ctx(ctx)
    cmd_list(container, console, plain=plain, as_json=as_json, refresh_usage=refresh_usage)


@app.command("status")
def status_cmd(ctx: typer.Context) -> None:
    """Show selected profile, active AP session, and credential store status."""
    container, console, _, as_json = _get_ctx(ctx)
    cmd_status(container, console, as_json=as_json)


@app.command("info")
def info_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name (interactive if omitted)."),
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Force live quota refresh."),
    cached: bool = typer.Option(False, "--cached", "-c", help="Use cached/stale data only (no network)."),
    models: bool = typer.Option(False, "--models", "-m", help="Show per-model quota breakdown."),
) -> None:
    """Show detailed metadata, usage overview, and optional per-model quotas."""
    container, console, plain, as_json = _get_ctx(ctx)
    cmd_info(
        container,
        console,
        profile=profile,
        as_json=as_json,
        refresh=refresh,
        cached=cached,
        models=models,
        plain=plain,
    )


@app.command("add")
def add_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="New profile name (interactive if omitted)."),
) -> None:
    """Create a new profile."""
    container, console, plain, _ = _get_ctx(ctx)
    cmd_add(container, console, profile=profile, plain=plain)


@app.command("rename")
def rename_cmd(
    ctx: typer.Context,
    old_name: str | None = typer.Argument(None, help="Existing profile name."),
    new_name: str | None = typer.Argument(None, help="New profile name."),
) -> None:
    """Rename an existing profile."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_rename(container, console, old_name=old_name, new_name=new_name)


@app.command("duplicate")
def duplicate_cmd(
    ctx: typer.Context,
    src: str | None = typer.Argument(None, help="Source profile name."),
    dst: str | None = typer.Argument(None, help="Destination profile name."),
) -> None:
    """Clone a profile without copying authentication credentials."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_duplicate(container, console, src_name=src, dst_name=dst)


@app.command("delete")
def delete_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name to delete."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    """Delete a profile and its AP-managed credentials."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_delete(container, console, profile=profile, yes=yes)


@app.command("use")
def use_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name to mark as selected."),
) -> None:
    """Mark a profile as the active/selected profile without launching agy."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_use(container, console, profile=profile)


@app.command(
    "switch",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def switch_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name (interactive if omitted)."),
    mode: str | None = typer.Option(None, "--mode", "-m", help="Launch mode: isolated or unified."),
) -> None:
    """Switch to a profile and launch Antigravity CLI (`agy`). Pass extra args after `--`."""
    container, console, _, _ = _get_ctx(ctx)
    extra_args = list(ctx.args)
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]
    cmd_switch(container, console, profile=profile, mode=mode, agy_args=extra_args)


@app.command("usage")
def usage_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Optional profile name."),
    show_all: bool = typer.Option(False, "--all", "-a", help="Show all profiles."),
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Force live API refresh."),
    cached: bool = typer.Option(False, "--cached", "-c", help="Use cached/stale data only (no network)."),
    models: bool = typer.Option(False, "--models", "-m", help="Show per-model quota breakdown."),
) -> None:
    """Show account usage and quota status."""
    container, console, plain, as_json = _get_ctx(ctx)
    cmd_usage(
        container,
        console,
        profile=profile,
        show_all=show_all,
        refresh=refresh,
        cached=cached,
        models=models,
        plain=plain,
        as_json=as_json,
    )


@app.command("quota")
def quota_cmd(
    ctx: typer.Context,
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Force live API refresh."),
    cached: bool = typer.Option(False, "--cached", "-c", help="Use cached/stale data only (no network)."),
    models: bool = typer.Option(False, "--models", "-m", help="Show per-model quota breakdown."),
) -> None:
    """Alias for `ap usage --all`."""
    container, console, plain, as_json = _get_ctx(ctx)
    cmd_usage(
        container,
        console,
        profile=None,
        show_all=True,
        refresh=refresh,
        cached=cached,
        models=models,
        plain=plain,
        as_json=as_json,
    )


@app.command("limits")
def limits_cmd(
    ctx: typer.Context,
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Force live API refresh."),
    cached: bool = typer.Option(False, "--cached", "-c", help="Use cached/stale data only (no network)."),
    models: bool = typer.Option(False, "--models", "-m", help="Show per-model quota breakdown."),
) -> None:
    """Alias for `ap usage --all`."""
    container, console, plain, as_json = _get_ctx(ctx)
    cmd_usage(
        container,
        console,
        profile=None,
        show_all=True,
        refresh=refresh,
        cached=cached,
        models=models,
        plain=plain,
        as_json=as_json,
    )


@app.command("login")
def login_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name (interactive if omitted)."),
    email: str | None = typer.Option(None, "--email", "-e", help="Expected Google account email."),
    force: bool = typer.Option(False, "--force", "-f", help="Replace any existing account binding."),
) -> None:
    """Launch an isolated OAuth sign-in flow for a profile."""
    container, console, plain, _ = _get_ctx(ctx)
    cmd_login(
        container,
        console,
        profile=profile,
        expected_email=email,
        force=force,
        plain=plain,
    )


@app.command("logout")
def logout_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name (interactive if omitted)."),
) -> None:
    """Clear AP-managed credentials for a profile."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_reset_auth(container, console, profile=profile)


@app.command("reset-auth")
def reset_auth_cmd(
    ctx: typer.Context,
    profile: str | None = typer.Argument(None, help="Profile name (interactive if omitted)."),
) -> None:
    """Clear AP-managed credentials for a profile so next login prompts cleanly."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_reset_auth(container, console, profile=profile)


@app.command("doctor")
def doctor_cmd(ctx: typer.Context) -> None:
    """Run environment, permission, credential-store, and installation diagnostics."""
    container, console, plain, as_json = _get_ctx(ctx)
    print_doctor_report(container, console, plain=plain, as_json=as_json)


@config_app.callback(invoke_without_command=True)
def config_root(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        container, console, _, as_json = _get_ctx(ctx)
        cmd_config_show(container, console, as_json=as_json)


@config_app.command("show")
def config_show_cmd(ctx: typer.Context) -> None:
    """Show current AP configuration."""
    container, console, _, as_json = _get_ctx(ctx)
    cmd_config_show(container, console, as_json=as_json)


@config_app.command("get")
def config_get_cmd(ctx: typer.Context, key: str = typer.Argument(..., help="Config key.")) -> None:
    """Get a configuration value."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_config_get(container, console, key=key)


@config_app.command("set")
def config_set_cmd(
    ctx: typer.Context,
    key: str = typer.Argument(..., help="Config key (e.g. agy-path)."),
    value: str = typer.Argument(..., help="New value."),
) -> None:
    """Set a configuration value."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_config_set(container, console, key=key, value=value)


@app.command("where")
def where_cmd(ctx: typer.Context) -> None:
    """Print resolved AP and Antigravity paths."""
    container, console, _, as_json = _get_ctx(ctx)
    cmd_where(container, console, as_json=as_json)


@app.command("logs")
def logs_cmd(
    ctx: typer.Context,
    lines: int = typer.Option(40, "--lines", "-n", help="Number of trailing log lines to show."),
) -> None:
    """Show recent AP log entries (secrets redacted)."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_logs(container, console, lines=lines)


@app.command("backup")
def backup_cmd(ctx: typer.Context, profile: str = typer.Argument(..., help="Profile name.")) -> None:
    """Create a zip backup of a profile's non-secret state."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_backup(container, console, profile=profile)


@app.command("restore")
def restore_cmd(
    ctx: typer.Context,
    profile: str = typer.Argument(..., help="Profile name."),
    archive: Path | None = typer.Option(None, "--archive", help="Path to backup zip archive."),
) -> None:
    """Restore a profile from backup."""
    container, console, _, _ = _get_ctx(ctx)
    cmd_restore(container, console, profile=profile, archive=archive)


@app.command("migrate")
def migrate_cmd(
    ctx: typer.Context,
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview migration without modifying files."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Apply migration without prompting."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Overwrite existing AP profiles."),
) -> None:
    """Non-destructively migrate legacy AGYP profiles into AP."""
    container, console, plain, _ = _get_ctx(ctx)
    cmd_migrate(container, console, dry_run=dry_run, yes=yes, overwrite=overwrite, plain=plain)


def main() -> None:
    app()
