# AP Architecture

## Package Layout

- `src/ap/cli.py`: Typer CLI entry point and global flags (`--plain`, `--no-color`, `--json`).
- `src/ap/commands/`: Thin command handlers (`profiles.py`, `switch.py`, `usage.py`, `auth.py`, `config.py`, `doctor.py`, `backup.py`, `migration.py`).
- `src/ap/core/`: Domain managers:
  - `container.py`: Dependency wiring (`AppContainer`).
  - `profile_store.py` / `profile_manager.py`: Profile directory and `profile.json` lifecycle.
  - `token_manager.py`: `.agy_accounts` slot pre-seeding, harvesting, and `safe_merge_token` sync.
  - `recovery_manager.py`: Transaction journal (`active_tx.json`) and dead-PID crash recovery.
  - `profile_context.py`: Isolated environment construction and unified-mode sync.
  - `process_manager.py`: Direct `subprocess.Popen(..., shell=False)` runner with `cwd` preservation.
  - `session_manager.py`: Coordinates the full `ap switch` lifecycle.
  - `quota_manager.py`: Quota API client, OAuth refresh, TTL cache, status classification.
  - `migration_manager.py`: Non-destructive legacy AGYP importer.
- `src/ap/platforms/`: OS adapters (`windows.py`, `linux.py`, `macos.py`) behind `PlatformAdapter`.
- `src/ap/security/`: `credential_store.py` (`keyring`), `locking.py` (`GlobalAuthLock`), `permissions.py` (ACLs, atomic writes, retry-on-lock), `secrets.py` (JWT/email parsing, `safe_merge_token`).
- `src/ap/terminal/`: Rich theme/tables/dashboard and Prompt Toolkit interactive selector.
- `src/ap/utils/`: `paths.py`, `validation.py`, `logging.py` (secret redaction), `formatting.py`.

## Session Flow (`ap switch <profile>`)

1. `RecoveryManager.recover_if_interrupted()` checks for any dead-PID `active_tx.json`.
2. `ProfileManager.get_profile()` validates the profile and loads metadata.
3. `GlobalAuthLock.acquire()` locks `locks/auth.lock` (refusing concurrent `ap switch` sessions).
4. `RecoveryManager.begin_transaction()` snapshots the current global `gemini:antigravity` credential into `backup:previous_global` and writes `transactions/active_tx.json`.
5. `CredentialStore` loads the profile's token into `gemini:antigravity` (or clears it for a fresh login).
6. `ProfileContext` builds the isolated environment (`USERPROFILE`/`HOME`/`APPDATA`/`LOCALAPPDATA` on Windows; `HOME`/`XDG_*` on POSIX) while keeping `cwd` unchanged.
7. A background daemon thread syncs refreshed tokens via `safe_merge_token` while `ProcessManager.run()` executes `agy`.
8. On exit, `SessionManager` runs a final sync, harvests/saves state, restores the previous global credential via `RecoveryManager.commit_and_restore()`, and releases `GlobalAuthLock`.
