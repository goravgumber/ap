"""Profile backup and restore commands (`ap backup`, `ap restore`)."""

from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from pathlib import Path

import typer
from rich.console import Console

from ap.core.container import AppContainer
from ap.core.profile_manager import ProfileError
from ap.security.permissions import restrict_file_permissions
from ap.utils.validation import ValidationError, validate_profile_name

_EXCLUDED_TOKEN_FILENAMES = frozenset(
    {
        "antigravity-oauth-token",
        "oauth_creds.json",
        "google_accounts.json",
        "keyring_token.json",
    }
)


def cmd_backup(container: AppContainer, console: Console, profile: str) -> None:
    try:
        summary = container.profile_mgr.get_profile(profile)
    except (ValidationError, ProfileError) as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    container.paths.ensure_base_dirs()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_path = container.paths.backups_dir / f"{summary.name}-{stamp}.zip"
    pdir = container.paths.profile_dir(summary.name)

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in pdir.rglob("*"):
            if item.is_file() and item.name not in _EXCLUDED_TOKEN_FILENAMES:
                zf.write(item, arcname=str(item.relative_to(pdir)))

    restrict_file_permissions(archive_path)
    console.print(
        f"[ap.ok]Backed up '{summary.name}' to[/] {archive_path}\n"
        "[ap.muted]Note: OAuth tokens remain in your OS credential store and are not exported in plaintext.[/]"
    )


def cmd_restore(
    container: AppContainer,
    console: Console,
    profile: str,
    archive: Path | None,
) -> None:
    try:
        safe = validate_profile_name(profile)
    except ValidationError as exc:
        console.print(f"[ap.err]Error:[/] {exc}")
        raise typer.Exit(code=1) from exc

    if archive is None:
        if not container.paths.backups_dir.exists():
            console.print("[ap.err]Error:[/] No backups directory found.")
            raise typer.Exit(code=1)
        matches = sorted(
            container.paths.backups_dir.glob(f"{safe}-*.zip"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not matches:
            console.print(f"[ap.err]Error:[/] No backups found for profile '{safe}'.")
            raise typer.Exit(code=1)
        archive = matches[0]

    if not archive.is_file():
        console.print(f"[ap.err]Error:[/] Backup archive '{archive}' not found.")
        raise typer.Exit(code=1)

    dest = container.paths.profile_dir(safe)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        for member in zf.infolist():
            target = (dest / member.filename).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise typer.Exit(code=1)
        zf.extractall(dest)

    console.print(f"[ap.ok]Restored '{safe}' from[/] {archive}")
