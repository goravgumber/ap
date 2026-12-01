# macOS Setup Guide

## Requirements

- Python 3.10+ (`brew install python`)
- Antigravity CLI (`agy`)

## Installation

```bash
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles
pipx install .
# or: python3 -m pip install --user -e .
```

Ensure `~/.local/bin` (or your Python user `bin` directory) is in `PATH` in `~/.zshrc`.

## Data & Credential Storage

- **Data directory**: `~/Library/Application Support/ap` (override with `AP_DATA_DIR`).
- **Credentials**: macOS Keychain via `keyring`.

## Limitations

- `MacOSAdapter` is implemented and configured in CI, though local verification in this repo was performed on Windows 10.
