"""Configuration, path, and log inspection commands (`ap config`, `ap where`, `ap logs`)."""

from __future__ import annotations

import json

import typer
from rich.console import Console

from ap.core.container import AppContainer


def _normalize_key(key: str) -> str:
    return key.strip().replace("-", "_")


def cmd_config_show(container: AppContainer, console: Console, as_json: bool) -> None:
    cfg = container.config_mgr.load_config()
    if as_json:
        typer.echo(json.dumps(cfg, indent=2))
        return
    console.print(f"[bold]Config file:[/] {container.paths.config_file}")
    for k, v in cfg.items():
        console.print(f"  {k:<20} = {v}")


def cmd_config_get(container: AppContainer, console: Console, key: str) -> None:
    norm = _normalize_key(key)
    try:
        val = container.config_mgr.get(norm)
    except KeyError as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo("" if val is None else str(val))


def cmd_config_set(container: AppContainer, console: Console, key: str, value: str) -> None:
    norm = _normalize_key(key)
    try:
        container.config_mgr.set(norm, value)
        console.print(f"[ap.ok]Updated {norm} = {value}[/]")
    except (KeyError, ValueError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc


def cmd_where(container: AppContainer, console: Console, as_json: bool) -> None:
    agy_exe = container.platform.resolve_agy_executable(container.config_mgr.get("agy_path"))
    info = {
        "data_dir": str(container.paths.data_dir),
        "profiles_dir": str(container.paths.profiles_dir),
        "config_file": str(container.paths.config_file),
        "log_file": str(container.paths.log_file),
        "backups_dir": str(container.paths.backups_dir),
        "agy_executable": str(agy_exe) if agy_exe else None,
        "legacy_agyp_dir": str(container.paths.legacy_agyp_dir),
    }
    if as_json:
        typer.echo(json.dumps(info, indent=2))
        return
    for k, v in info.items():
        console.print(f"  {k:<18}: {v or 'not found'}")


def cmd_logs(container: AppContainer, console: Console, lines: int) -> None:
    log_file = container.paths.log_file
    if not log_file.exists():
        console.print("[ap.muted]No log entries recorded yet.[/]")
        return
    content = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in content[-max(1, lines) :]:
        console.print(line, markup=False)
