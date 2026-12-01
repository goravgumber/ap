<div align="center">

<br />

<img src="assets/ap-logo.svg?v=2" alt="AP - Antigravity Profiles" width="600" />

<br /><br />

# AP — Antigravity Profiles

**All your Antigravity accounts. One powerful terminal.**

A Windows-first, cross-platform CLI for managing isolated Google Antigravity (`agy`) accounts, switching profiles, monitoring supported quota usage, and managing authentication from one terminal.

<p>
  <a href="https://github.com/goravgumber/ap/blob/main/CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.1.0-7C3AED?style=for-the-badge" alt="Version 0.1.0" /></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.10%2B-3B82F6?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="docs/WINDOWS.md"><img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0EA5E9?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10/11" /></a>
  <a href="docs/LINUX.md"><img src="https://img.shields.io/badge/Linux-supported-06B6D4?style=for-the-badge&logo=linux&logoColor=white" alt="Linux" /></a>
  <a href="docs/MACOS.md"><img src="https://img.shields.io/badge/macOS-supported-6366F1?style=for-the-badge&logo=apple&logoColor=white" alt="macOS" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-8B5CF6?style=for-the-badge" alt="MIT License" /></a>
  <a href="https://github.com/goravgumber/ap/actions/workflows/tests.yml"><img src="https://github.com/goravgumber/ap/actions/workflows/tests.yml/badge.svg" alt="GitHub Actions CI" /></a>
</p>

<br />

**Switch &nbsp;·&nbsp; Isolate &nbsp;·&nbsp; Monitor &nbsp;·&nbsp; Backup &nbsp;·&nbsp; Migrate**

```bash
ap switch p2
```

</div>

---

## Terminal Preview

Manage profiles and inspect model-level quota usage without leaving your terminal.

<div align="center">
  <img
    src="assets/terminal-showcase.png"
    alt="AP terminal showing profile management and model-level quota usage with anonymized demonstration data"
    width="100%"
  />
  <p><em>Terminal preview — illustrative profiles and synthetic quota data.</em></p>
</div>

---

## Project Overview

<table>
<tr>
<td width="50%" valign="top">

### Why AP Exists

If you work across multiple Antigravity subscriptions (`p1`, `p2`, `p3`, `p4`), hitting a usage limit mid-session normally forces you to log out, re-authenticate in a browser, and risk overwriting local configuration or terminal state.

**AP** keeps every account in its own isolated profile directory (`USERPROFILE`, `HOME`, `APPDATA`, `LOCALAPPDATA` on Windows; `HOME` and `XDG_*` on Linux/macOS) backed by your OS credential store.

When you run `ap switch p2`, AP acquires a global auth lock, swaps the active credential transactionally, launches `agy` in your **current working directory**, forwards all CLI arguments, and restores your previous global credential on exit.

</td>
<td width="50%" valign="top">

### Interactive Dashboard *(Illustrative Sample)*

```text
╭────────── AP — ANTIGRAVITY PROFILES v0.1.0 ──────────╮
│                                                      │
│  NAME    ACCOUNT              USAGE       STATUS     │
│  * p1    sample1@example.com  82% left    AVAILABLE  │
│    p2    sample2@example.com  18% left    NEAR LIMIT │
│    p3    sample3@example.com  0% left     EXHAUSTED  │
│    p4    (not signed in)      Unknown     UNKNOWN    │
│                                                      │
│  Quick Actions:                                      │
│  [1] Switch  [2] Add  [3] Usage  [4] Details         │
│  [5] Doctor  [Q] Quit                                │
╰──────────────────────────────────────────────────────╯
```

<sub>*Sample values above are illustrative placeholders; live quota is queried from supported Antigravity endpoints.*</sub>

</td>
</tr>
</table>

---

## Why AP?

- ✅ **Manage multiple Antigravity subscriptions** (`p1`, `p2`, `p3`, `p4`) cleanly from one tool.
- ⚡ **Switch profiles with a single command** (`ap switch p2`) without manually logging out and signing back in.
- 🔒 **Keep profile state isolated** with per-profile home, config, and cache directories while preserving your terminal's `cwd`.
- 🚀 **Preserve authentication safely** via OS-native credential storage, transactional swaps, and crash recovery.
- 📊 **Monitor supported quota information** for Gemini and Claude with explicit `live`, `cached`, `stale`, and `unavailable` indicators.
- ✨ **Use a clean terminal interface** built with Rich and Prompt Toolkit that works across Windows, Linux, and macOS.

---

## Key Features

<table>
<tr>
<td width="25%" valign="top">

### 👤 Multiple Profiles
Create, list, inspect, rename, duplicate, select, and delete profiles cleanly.

</td>
<td width="25%" valign="top">

### ⚡ Fast Switching
Switch accounts in one command with `ap switch p2` and forward extra `agy` flags.

</td>
<td width="25%" valign="top">

### 📊 Usage & Quotas
Inspect supported Gemini and Claude quota metrics and reset countdowns.

</td>
<td width="25%" valign="top">

### 🔐 Secure Storage
Store profile tokens in Windows Credential Manager, macOS Keychain, or Linux Secret Service.

</td>
</tr>
<tr>
<td width="25%" valign="top">

### 🖥️ Cross-Platform
Windows-first native execution (PowerShell, CMD, Windows Terminal) plus Linux & macOS.

</td>
<td width="25%" valign="top">

### 🔄 Backup & Migration
Back up and restore non-secret state, and migrate legacy `~/agyp-profiles/` safely.

</td>
<td width="25%" valign="top">

### 🩺 Diagnostics
Verify `agy` discovery, permissions, locks, and credential store health via `ap doctor`.

</td>
<td width="25%" valign="top">

### ✨ Clean TUI
Interactive Rich + Prompt Toolkit dashboard with `--plain`, `--no-color`, and `--json`.

</td>
</tr>
</table>

---

## Quick Start

AP is installed directly from this repository (it is not published on PyPI yet). Requires **Python 3.10+** and an installed **Antigravity CLI (`agy`)**.

### Step 1 — Clone

```bash
git clone https://github.com/goravgumber/ap.git
cd ap
```

### Step 2 — Install

```powershell
# Recommended: install locally with pipx
pipx install .

# Or with uv
uv tool install .

# Or editable install with pip
python -m pip install -e .
```

<details>
<summary>PATH &amp; Antigravity CLI (<code>agy</code>) troubleshooting</summary>

- **If `ap` is not recognized**: add your Python `Scripts` directory (e.g. `%LOCALAPPDATA%\Programs\Python\Python312\Scripts`) or `%USERPROFILE%\.local\bin` (Windows `pipx`/`uv`) / `~/.local/bin` (Linux/macOS) to `PATH`, then open a new terminal.
- **If `agy` is not found**: run `ap doctor` or `ap where`, or configure `ap config set agy-path "C:\path\to\agy.exe"` / `AP_AGY_PATH`.

</details>

### Step 3 — Start

```bash
# Open the interactive dashboard
ap
```

---

## Getting Started with Multiple Accounts

Creating a profile (`ap add`) only creates its isolated directory structure—it does **not** authenticate it. Use `ap login` to bind each profile to its own Google account.

### Step 1 — Create profiles

```powershell
ap add p1
ap add p2
ap add p3
ap add p4
```

You can also run `ap add` without arguments for an interactive creation flow.

### Step 2 — Authenticate each profile separately

```powershell
ap login p1
ap login p2
ap login p3
ap login p4
```

Each `ap login` clears the temporary global Antigravity slot, launches an isolated environment (and a private/incognito browser window when available), and waits for you to sign in with the **intended Google account** for that profile. After sign-in, AP verifies the email identity and saves the token under that profile.

### Step 3 — Verify profile identity

```powershell
ap list
ap info p1
ap info p2
```

Confirm that each profile shows its own distinct Google email address and `Connected` status.

### Step 4 — Switch between profiles

```powershell
ap switch p1
ap switch p2
```

AP acquires an exclusive global authentication lock (`auth.lock`), backs up your previous global credential, loads the selected profile's credential, launches `agy` in your current working directory, and restores your previous global credential on exit.

> **Note:** Because `agy` uses a single global credential entry (`gemini:antigravity`), AP blocks concurrent `ap switch` or `ap login` sessions to prevent accounts from overwriting each other.

### Step 5 — Change an account

If you accidentally signed into the wrong Google account for a profile:

```powershell
ap reset-auth p2
ap login p2
```

`ap reset-auth` clears only `p2`'s AP-managed credentials so you can bind a different Google account cleanly.

---

## Command Reference

Global options (placed before the subcommand): `--plain`, `--no-color`, `--json`.

<details open>
<summary><strong>👤 Profile Management</strong></summary>

```bash
ap                     # Launch interactive dashboard
ap list                # List all profiles (fast cache-only usage status)
ap list --refresh-usage # Fetch live usage for all profiles before listing
ap status              # Show selected profile, active session, and keyring backend
ap info p1             # Show profile details & usage (fetches live if uncached)
ap info p1 --refresh   # Force live quota refresh
ap info p1 --cached    # Show cached/stale data only (no network)
ap info p1 --models    # Include per-model quota breakdown
ap add p1              # Create a new profile
ap rename p1 work      # Rename a profile and move its AP credential
ap duplicate p1 p2     # Clone a profile without copying auth credentials
ap delete p2           # Delete a profile and its AP credential (--yes to skip prompt)
ap use p1              # Mark p1 as selected without launching agy
```

</details>

<details open>
<summary><strong>⚡ Account Switching</strong></summary>

```bash
ap switch              # Open interactive profile selector and launch agy
ap switch p1           # Switch to p1 and launch agy (isolated mode)
ap switch p2           # Switch to p2 and launch agy
ap switch p3 --mode unified
ap switch p4 -- --model gemini-3.8-flash-high
```

</details>

<details open>
<summary><strong>📊 Usage &amp; Quotas</strong></summary>

```bash
ap usage                          # Show family summary for all profiles (uses TTL cache)
ap usage --all                    # Show all profiles explicitly
ap usage --all --refresh          # Force live API refresh across all profiles
ap usage --all --models --refresh # Per-model quota breakdown across all profiles
ap usage p1 --models              # Per-model quota breakdown for p1
ap usage p1 --models --refresh    # Force live per-model refresh for p1
ap usage --cached                 # Cache-only mode (no network requests)
ap quota                          # Alias for `ap usage --all`
ap limits                         # Alias for `ap usage --all`
```

<sub>**Note on authentication vs. usage:** A profile can be `Connected` (authenticated) while quota data is `unavailable` or `stale` (for example, on network timeout, rate limiting, or expired tokens). Summary percentages show the lowest remaining % per family; use `--models` for individual model quotas and reset times.</sub>

</details>

<details open>
<summary><strong>🔐 Authentication</strong></summary>

```bash
ap login p1            # Launch agy under p1 to authenticate
ap logout p1           # Clear AP-managed credentials for p1
ap reset-auth p1       # Clear AP-managed credentials and local .gemini tokens
```

</details>

<details open>
<summary><strong>🛠️ Diagnostics &amp; Configuration</strong></summary>

```bash
ap doctor              # Run OS, Python, agy, permission, and keyring diagnostics
ap config              # Show current configuration (same as `ap config show`)
ap config show         # Show current configuration
ap config get agy-path # Read a single config key
ap config set agy-path "C:\path\to\agy.exe"
ap where               # Print resolved AP data, config, log, backup, and agy paths
ap logs                # Print trailing lines from AP's secret-redacted log (--lines N)
```

</details>

<details open>
<summary><strong>💾 Backup &amp; Migration</strong></summary>

```bash
ap backup p1           # Create a non-secret zip backup of p1
ap restore p1          # Restore p1 from the latest backup (--archive <path>)
ap migrate --dry-run   # Preview non-destructive migration from ~/agyp-profiles/
ap migrate             # Migrate legacy AGYP profiles into AP
```

</details>

Shell completions (PowerShell, Bash, Zsh, Fish) are available via Typer:

```bash
ap --install-completion
```

---

## Architecture

```mermaid
flowchart TD
    CLI["CLI & Dashboard<br/>cli.py · commands/ · terminal/"] --> PM["ProfileManager & ProfileStore<br/>profile.json · home/"]
    CLI --> SM["SessionManager<br/>session_manager.py"]
    CLI --> QM["QuotaManager<br/>quota_manager.py"]
    SM --> LOCK["GlobalAuthLock<br/>locks/auth.lock"]
    SM --> REC["RecoveryManager<br/>transactions/active_tx.json"]
    SM --> CS["CredentialStore<br/>keyring (ap.antigravity-profiles)"]
    SM --> CTX["ProfileContext & PlatformAdapter<br/>windows.py · linux.py · macos.py"]
    CTX --> PROC["ProcessManager<br/>subprocess.Popen (shell=False)"]
    PROC --> AGY["Antigravity CLI (agy)"]
```

- **CLI layer** (`src/ap/cli.py`, `src/ap/commands/`): Typer command parsing, global output flags, and command dispatch.
- **Profile manager & storage** (`core/profile_manager.py`, `core/profile_store.py`): Validates profile names, manages `profile.json`, and isolates `home/` sandboxes.
- **Authentication & credential store** (`security/credential_store.py`, `security/secrets.py`): OS-native `keyring` wrapper with `safe_merge_token` ownership checks.
- **Platform adapters** (`platforms/windows.py`, `platforms/linux.py`, `platforms/macos.py`): OS-specific `agy` discovery, env isolation, PID checks, and private browser helpers.
- **Process & session managers** (`core/process_manager.py`, `core/session_manager.py`): Runs `agy` directly with `shell=False` and `cwd` preserved, while syncing tokens in the background.
- **Quota & recovery managers** (`core/quota_manager.py`, `core/recovery_manager.py`): Fetches cached/live quota metrics and recovers interrupted transactions.
- **Terminal dashboard** (`terminal/dashboard.py`, `terminal/profile_selector.py`, `terminal/tables.py`): Rich + Prompt Toolkit UI.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full session lifecycle.

---

## Security & Account Isolation

- **OS-backed credential storage**: Per-profile OAuth tokens are stored in your OS credential store (`WinVaultKeyring` on Windows, Keychain on macOS, Secret Service on Linux) under `service="ap.antigravity-profiles"`, `username="profile:<name>"`. AP does **not** fall back to plaintext files if no secure backend is available.
- **Profile directory isolation**: In default `isolated` mode, AP sets `USERPROFILE`, `HOME`, `APPDATA`, and `LOCALAPPDATA` (Windows) or `HOME` and `XDG_*` (Linux/macOS) to `<AP_DATA>/profiles/<name>/home/`, keeping your terminal `cwd` unchanged.
- **Global authentication lock & concurrent session restriction**: Because Antigravity (`agy`) reads a single shared global credential target (`service="gemini"`, `username="antigravity"`), `ap switch` acquires an exclusive lock (`auth.lock` via `msvcrt.locking` on Windows / `fcntl.flock` on POSIX). **Simultaneous sessions using different profiles are intentionally blocked** so accounts cannot overwrite each other's active token.
- **Pre-session backup & crash recovery**: Before modifying `gemini:antigravity`, AP snapshots any existing global credential into `backup:previous_global` in the OS credential store and writes `active_tx.json`. When `agy` exits—or on next startup if crashed—AP syncs updated profile tokens and restores the previous global credential.
- **Secret protection**: Logs pass through a secret-redacting filter (`Bearer`, `access_token`, `refresh_token`, `id_token`, `GOCSPX-*`), `ap backup` excludes token files, and `ap doctor` never prints secrets.

See [docs/SECURITY.md](docs/SECURITY.md) for full details and known limitations.

---

## Platform Support

| Platform | Adapter | Status | Notes |
| :--- | :--- | :--- | :--- |
| 🪟 **Windows 10 / 11** | `WindowsAdapter` | **Primary target · Verified locally** | Native `agy.exe` discovery, Windows Credential Manager, `msvcrt.locking`, `USERPROFILE`/`APPDATA`/`LOCALAPPDATA` isolation, PowerShell & CMD |
| 🐧 **Linux** | `LinuxAdapter` | Implemented · CI configured | `HOME`/`XDG_*` isolation, `fcntl.flock`, Secret Service via `keyring`; awaiting native host validation |
| 🍎 **macOS** | `MacOSAdapter` | Implemented · CI configured | `HOME`/`XDG_*` isolation, `fcntl.flock`, Keychain via `keyring`; awaiting native host validation |

Platform guides: [docs/WINDOWS.md](docs/WINDOWS.md) · [docs/LINUX.md](docs/LINUX.md) · [docs/MACOS.md](docs/MACOS.md) · [docs/MIGRATION.md](docs/MIGRATION.md)

---

## Testing & Quality

Reported **local Windows 10 (Python 3.12.10)** verification results (using mocked `agy` executables and an in-memory keyring backend for automated tests):

- `python -m pytest -v`: **72 passed, 1 skipped** (`tests/unit`, `tests/integration`, `tests/windows`; opt-in local smoke check skipped by default)
- `ruff check src tests`: **All checks passed**
- `python -m compileall -q src`: **Passed**
- `python -m pip install -e .`: **Passed** (`ap` console script verified)
- `ap --version`, `ap --help`, `ap doctor`: **Passed**

Cross-platform GitHub Actions CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) is configured for `windows-latest`, `ubuntu-latest`, and `macos-latest` on Python `3.10`, `3.11`, and `3.12`.

---

## Author & License

**Created and maintained by Gorav Gumber**

- **GitHub:** https://github.com/goravgumber
- **Repository:** https://github.com/goravgumber/ap
- **License:** MIT License

Documentation & Legal: [LICENSE](LICENSE) · [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [docs/SECURITY.md](docs/SECURITY.md)

<sub>AP includes third-party attribution and preserved upstream MIT copyright notices for adapted components from the original <code>agyp</code> project in <a href="THIRD_PARTY_NOTICES.md">THIRD_PARTY_NOTICES.md</a>.</sub>

---

<div align="center">

### ⭐ If AP is useful to you, consider giving the repository a star!

Contributions, bug reports, and feature requests are welcome via [GitHub Issues](https://github.com/goravgumber/ap/issues) and [Pull Requests](https://github.com/goravgumber/ap/pulls).

<br />

<img src="assets/ap-logo-mark.svg" alt="AP - Antigravity Profiles" width="64" />

**AP - Antigravity Profiles**  
*Switch accounts. Keep your workflow moving.*

</div>
