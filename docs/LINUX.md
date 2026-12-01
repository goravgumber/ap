# Linux Setup Guide

## Requirements

- Python 3.10+
- A desktop Secret Service daemon (`gnome-keyring`, `kwallet`, or `python3-dbus`) for `keyring`
- Antigravity CLI (`agy`)

## Installation

```bash
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles
pipx install .
# or: python3 -m pip install --user -e .
```

Ensure `~/.local/bin` is in `PATH` (`~/.bashrc` or `~/.zshrc`):

```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Data & Credential Storage

- **Data directory**: `$XDG_DATA_HOME/ap` (default `~/.local/share/ap`, override with `AP_DATA_DIR`).
- **Credentials**: Linux Secret Service via `keyring`.

## Limitations

- On headless/SSH sessions without an unlocked Secret Service D-Bus session, `keyring` may be unavailable and `ap doctor` will report `Credential Store: FAIL`.
- Linux execution is supported by `LinuxAdapter` and configured in CI, though local verification in this repo was performed on Windows 10.
