# AP — Antigravity Profiles

**Manage multiple Google Antigravity (`agy`) accounts cleanly from a single terminal on Windows, Linux, and macOS.**

AP lets you keep separate Antigravity profiles (such as `p1`, `p2`, `p3`, `p4`), switch between accounts directly from your terminal with `ap switch <profile>`, monitor supported quota usage, and isolate each account's state and credentials without repeatedly logging out and signing back in.

---

## Project Overview

If you use multiple Antigravity subscriptions, hitting a rate limit mid-session normally forces you to log out, re-authenticate in a browser, and risk overwriting local configuration or terminal state.

AP solves this with a dedicated profile manager:

- **Isolated profiles**: Each profile gets its own isolated home/config/cache directory (`USERPROFILE`, `HOME`, `APPDATA`, `LOCALAPPDATA` on Windows; `HOME` and `XDG_*` on Linux/macOS) and its own AP-managed credential entry in your OS credential store.
- **Fast account switching**: Running `ap switch p2` acquires a global auth lock, swaps the active credential transactionally, launches `agy` in your **current working directory**, forwards all CLI arguments, and restores your previous global credential when `agy` exits.
- **Windows-first cross-platform support**: Built natively for Windows 10/11 (Windows Terminal, PowerShell 5.1/7+, and Command Prompt) without Bash, WSL, or symlink privileges, while also supporting Linux and macOS via dedicated platform adapters.

---

## Features

- **Multiple profile management**: Create, list, inspect, rename, duplicate (stripping auth state), select, and delete profiles.
- **Isolated account state**: Separate per-profile directories for `.gemini`, configs, and caches, plus optional `--mode unified` when you want shared `HOME` history with token-only switching.
- **Fast profile switching**: `ap switch <profile>` (or interactive selector when `<profile>` is omitted) launches a new `agy` process under the chosen profile.
- **Windows-native process launching**: Uses `subprocess.Popen(..., shell=False)` with full support for spaces, quotes, and Unicode in forwarded arguments.
- **PowerShell and CMD support**: Tested in Windows PowerShell and CMD; includes `--plain`, `--no-color`, and `--json` output modes.
- **Linux and macOS adapters**: Native path resolution, `HOME`/`XDG_*` isolation, `fcntl.flock` locking, and Keychain / Secret Service support.
- **Usage and quota monitoring**: Queries Antigravity's supported quota APIs (`retrieveUserQuotaSummary` and `fetchAvailableModels`) with TTL caching, 401 token refresh, and explicit `live`, `cached`, `stale`, and `unavailable` indicators.
- **Interactive terminal dashboard**: Rich + Prompt Toolkit interface launched by running `ap` with no arguments.
- **Secure OS-backed credential storage**: Uses `keyring` (Windows Credential Manager, macOS Keychain, Linux Secret Service) instead of plaintext token files.
- **Profile backup and migration**: Create non-secret zip backups (`ap backup` / `ap restore`) and non-destructively migrate legacy `~/agyp-profiles/` (`ap migrate --dry-run`).
- **Diagnostics**: `ap doctor` verifies OS, Python, `agy` discovery, credential store availability, permissions, locks, and migration status without exposing secrets.
- **Session recovery**: Automatically recovers interrupted transactions (`active_tx.json`) if a previous session crashed or was terminated abruptly.
- **Shell completions**: Built-in Typer completion support (`ap --install-completion`) for PowerShell, Bash, Zsh, and Fish.

---

## Installation

AP requires **Python 3.10+** and an installed **Antigravity CLI (`agy`)**.

### Windows (PowerShell / CMD)

```powershell
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles

# Recommended: install with pipx
pipx install .

# Or with uv
uv tool install .

# Or with pip
python -m pip install -e .
```

**PowerShell PATH troubleshooting:**
If `ap` is not recognized, ensure your Python `Scripts` directory (e.g., `%LOCALAPPDATA%\Programs\Python\Python312\Scripts`) or `%USERPROFILE%\.local\bin` (for `pipx`/`uv`) is in your `PATH`, then restart your terminal.

**Antigravity CLI (`agy.exe`) discovery:**
AP searches `AP_AGY_PATH`, `ap config set agy-path`, `PATH`, and standard Windows locations such as `%LOCALAPPDATA%\agy\bin\agy.exe`.

See [docs/WINDOWS.md](docs/WINDOWS.md) for full Windows details.

### Linux

```bash
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles
pipx install .
# or: python3 -m pip install --user -e .
```

Requires a Secret Service backend (`gnome-keyring`, `kwallet`, or `python3-dbus`) for `keyring`. Ensure `~/.local/bin` is in `PATH`. See [docs/LINUX.md](docs/LINUX.md).

### macOS

```bash
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles
pipx install .
# or: python3 -m pip install --user -e .
```

Uses macOS Keychain via `keyring`. Ensure `~/.local/bin` (or Python's user `bin` directory) is in `PATH`. See [docs/MACOS.md](docs/MACOS.md).

---

## Quick Start

```powershell
# Launch interactive dashboard
ap

# Check CLI help, version, and environment diagnostics
ap --help
ap --version
ap doctor

# Create and list profiles
ap add p1
ap add p2
ap list

# Sign in and switch between profiles
ap login p1
ap switch p1
ap switch p2

# Pass extra flags to agy after --
ap switch p2 -- --model gemini-3.8-flash-high

# Check usage and quotas
ap usage
ap usage --all
```

---

## Command Reference

Global options (placed before the subcommand): `--plain`, `--no-color`, `--json`.

### Profile Management

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap list` | — | List all profiles, accounts, cached usage, and status |
| `ap status` | — | Show selected profile, active session, and credential backend |
| `ap info <profile>` | `profile` | Show account, auth status, usage, timestamps, disk size, and path |
| `ap add <profile>` | `profile` | Create a new profile |
| `ap rename <old> <new>` | `old`, `new` | Rename a profile and move its AP-managed credential |
| `ap duplicate <src> <dst>` | `src`, `dst` | Clone a profile without copying auth tokens or `.gemini` credentials |
| `ap delete <profile>` | `--yes`, `-y` | Delete a profile and its AP-managed credential |
| `ap use <profile>` | `profile` | Mark a profile as selected without launching `agy` |

### Account Switching

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap switch [profile]` | `--mode`, `-m` (`isolated` \| `unified`), `-- <agy-args...>` | Switch to a profile (interactive selector if omitted) and launch `agy` in the current working directory |

### Usage and Quotas

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap usage [profile]` | `--all` (`-a`), `--refresh` (`-r`) | Show Gemini/Claude quota buckets, source (`live`/`cached`/`stale`/`unavailable`), and status |
| `ap quota` | `--refresh` (`-r`) | Alias for `ap usage --all` |
| `ap limits` | `--refresh` (`-r`) | Alias for `ap usage --all` |

### Authentication

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap login <profile>` | `profile` | Launch `agy` under `<profile>` to complete authentication |
| `ap logout <profile>` | `profile` | Clear AP-managed credentials for `<profile>` |
| `ap reset-auth <profile>` | `profile` | Clear AP-managed credentials and local `.gemini` tokens for `<profile>` |

### Configuration

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap config show` | — | Show current configuration (`ap config` defaults to `show`) |
| `ap config get <key>` | `key` | Print a configuration value |
| `ap config set <key> <val>` | `key`, `val` | Update `agy-path`, `default-mode`, `quota-cache-ttl`, or `auto-sync-interval` |

### Diagnostics

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap doctor` | — | Check OS, Python, `agy`, credential store, permissions, locks, and migration status |
| `ap where` | — | Print resolved AP data, profile, config, log, backup, and `agy` paths |
| `ap logs` | `--lines` (`-n`, default `40`) | Print trailing lines from AP's secret-redacted log |

### Backups and Migration

| Command | Arguments / Options | Description |
| :--- | :--- | :--- |
| `ap backup <profile>` | `profile` | Create a zip archive of non-secret profile files in AP's backups directory |
| `ap restore <profile>` | `--archive` | Restore a profile from the latest (or specified) backup archive |
| `ap migrate` | `--dry-run`, `--yes` (`-y`), `--overwrite` | Non-destructively migrate legacy `~/agyp-profiles/` into AP |

---

## Architecture

- **CLI layer** (`src/ap/cli.py`, `src/ap/commands/`): Typer command routing, global output flags, and Rich/Prompt Toolkit terminal UI (`src/ap/terminal/`).
- **Profile management** (`core/profile_store.py`, `core/profile_manager.py`): Manages `profile.json`, `home/` sandboxes, validation, and credential lifecycle.
- **Credential storage** (`security/credential_store.py`, `security/secrets.py`): OS-native `keyring` wrapper with isolated `ap.antigravity-profiles` keys and `safe_merge_token`.
- **Platform adapters** (`platforms/windows.py`, `platforms/linux.py`, `platforms/macos.py`): OS-specific `agy` discovery, environment isolation, PID liveness checks, and private browser helpers.
- **Process manager** (`core/process_manager.py`): Direct `subprocess.Popen(..., shell=False)` execution preserving `cwd` and forwarding signals/exit codes.
- **Session lifecycle** (`core/session_manager.py`): Coordinates recovery check → `GlobalAuthLock` → transaction journal → credential swap → background sync → `agy` execution → final sync → global credential restore.
- **Quota manager** (`core/quota_manager.py`): Queries Antigravity quota APIs with TTL caching and OAuth refresh.
- **Recovery mechanism** (`core/recovery_manager.py`): Tracks `active_tx.json` and restores pre-session global credentials if a session terminates abnormally.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for more detail.

---

## Security Model

- **Token storage**: Per-profile tokens are stored in your OS credential store (`WinVaultKeyring` on Windows, Keychain on macOS, Secret Service on Linux) under `service="ap.antigravity-profiles"`, `username="profile:<name>"`. AP does not fall back to plaintext token files if no secure backend is available.
- **Global authentication locking**: Because Antigravity (`agy`) reads a single global credential (`service="gemini"`, `username="antigravity"`), AP acquires an exclusive lock (`auth.lock` via `msvcrt.locking` on Windows / `fcntl.flock` on POSIX) during `ap switch`. **Concurrent sessions using different profiles are intentionally blocked** so accounts cannot overwrite each other's active token.
- **Backup and recovery**: Before modifying `gemini:antigravity`, AP backs up any existing global credential in the OS credential store (`backup:previous_global`) and restores it when `agy` exits (or on next startup if crashed).
- **Secret protection**: Logs pass through a secret-redacting filter (`Bearer`, `access_token`, `refresh_token`, `id_token`, `GOCSPX-*`), `ap backup` excludes token files, and `ap doctor` never prints secrets.

See [docs/SECURITY.md](docs/SECURITY.md) for known limitations.

---

## Data Storage

AP stores non-secret profile state, metadata, logs, locks, and backups via `platformdirs` (override with `AP_DATA_DIR`):

- **Windows**: `%LOCALAPPDATA%\ap\`
- **Linux**: `$XDG_DATA_HOME/ap/` (default `~/.local/share/ap/`)
- **macOS**: `~/Library/Application Support/ap/`

Inside `AP_DATA`:
- `config/config.json` & `config/state.json`
- `profiles/<name>/profile.json` & `profiles/<name>/home/`
- `backups/`, `logs/ap.log`, `locks/`, `transactions/`

---

## Testing

Local verification on **Windows 10 (Python 3.12.10)**:

- `ruff check src tests`: passed.
- `python -m compileall -q src`: passed.
- `python -m pytest -v`: **45 passed** (unit, validation, quota, migration, Windows adapter, and mocked `agy` integration tests).

**Platform verification scope:**
- **Windows 10**: Verified locally (`pytest`, `ruff`, `ap --version`, `ap --help`, `ap doctor`, `ap where`, `ap status`).
- **Linux & macOS**: Adapters and GitHub Actions CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) are implemented, but have not yet been executed on live Linux/macOS hosts.

---

## Troubleshooting

- **`ap` not found after install**: Add your Python `Scripts` directory (Windows) or `~/.local/bin` (Linux/macOS / `pipx`) to `PATH` and open a new terminal.
- **`agy` not found**: Run `ap doctor` or `ap where`. Set `ap config set agy-path "C:\path\to\agy.exe"` or `AP_AGY_PATH`.
- **Credential store unavailable**: On Linux, ensure a Secret Service daemon (`gnome-keyring` / `kwallet`) is running. Run `ap doctor` to inspect the active `keyring` backend.
- **Another AP session is currently active**: Wait for the active `ap switch` session to exit; if it crashed, run `ap status` or `ap doctor` to trigger automatic recovery.
- **File locked on Windows during `delete` or `rename`**: Close any running `agy.exe` process using that profile and retry.

---

## Development and Contributing

```powershell
python -m pip install -e ".[dev]"
ruff check src tests
python -m pytest -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

---

## Author and License

**Author & Maintainer:** Gorav Gumber  
**GitHub:** https://github.com/goravgumber  
**Repository:** https://github.com/goravgumber/antigravity-profiles  
**License:** MIT License — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
