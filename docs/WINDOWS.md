# Windows Setup Guide (Windows 10 / 11)

## Requirements

- Windows 10 or Windows 11
- Python 3.10+ (`python --version`)
- Antigravity CLI (`agy.exe`)

No Bash, WSL, Administrator privileges, or Developer Mode symlink permissions are required.

## Installation

### PowerShell

```powershell
git clone https://github.com/goravgumber/ap.git
cd ap
pipx install .
# Or with uv:
# uv tool install .
# Or with pip:
# python -m pip install -e .
```

### Command Prompt (CMD)

```cmd
git clone https://github.com/goravgumber/ap.git
cd ap
python -m pip install -e .
```

### PATH Configuration

If `ap` is not recognized after installation:
- For `pip`: add `%LOCALAPPDATA%\Programs\Python\Python312\Scripts` (matching your Python version) to your user `PATH`.
- For `pipx` / `uv`: run `pipx ensurepath` (or add `%USERPROFILE%\.local\bin` to `PATH`), then open a new terminal.

## Windows Credential Manager

AP stores per-profile OAuth tokens in **Windows Credential Manager** (`WinVaultKeyring`) under `ap.antigravity-profiles` (`profile:<name>`).

Because `agy.exe` (`go-keyring`) reads and writes `LegacyGeneric:target=gemini:antigravity` as **UTF-8** JSON (whereas Python's `keyring` uses UTF-16-LE), AP uses a native Win32 `advapi32.dll` (`CredReadW` / `CredWriteW` / `CredDeleteW`) bridge for `gemini:antigravity` during `ap login` and `ap switch`, restoring your previous global credential when `agy.exe` exits.

## Executable Detection (`agy.exe`)

AP resolves `agy.exe` in this order:
1. `AP_AGY_PATH` environment variable
2. `ap config set agy-path "C:\path\to\agy.exe"`
3. `PATH` (`shutil.which("agy")`)
4. `%LOCALAPPDATA%\agy\bin\agy.exe`, `%LOCALAPPDATA%\Programs\agy\agy.exe`, `%USERPROFILE%\.gemini\antigravity-cli\bin\agy.exe`, `%PROGRAMFILES%\Antigravity\agy.exe`

## Common Errors

- **File locked during `delete` or `rename`**: Close any running `agy.exe` process using that profile; AP retries briefly on `PermissionError` before reporting the lock.
- **Unicode / box-drawing issues in legacy CMD**: Run `ap --plain ...` for ASCII-only tables.
- **`Another AP session is currently active`**: Wait for the running `ap switch` session to finish, or run `ap doctor` if the previous process crashed.

## Upgrading & Uninstalling

```powershell
pipx upgrade antigravity-profiles
pipx uninstall antigravity-profiles
```

Uninstalling removes the `ap` CLI without deleting your `%LOCALAPPDATA%\ap` profiles or Windows Credential Manager entries.

## Manual Two-Account Acceptance Checklist

To verify live multi-account switching with two real Google accounts on Windows:

```powershell
ap add p1
ap add p2
ap login p1 --email first-account@example.com
ap login p2 --email second-account@example.com
ap list
ap switch p1
ap switch p2
```

Confirm:
1. `ap list` shows `first-account@example.com` for `p1` and `second-account@example.com` for `p2`.
2. `ap switch p1` launches `agy.exe` authenticated as the first account; exiting restores your previous global credential.
3. `ap switch p2` launches `agy.exe` authenticated as the second account.
