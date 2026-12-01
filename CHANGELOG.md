# Changelog

All notable changes to **AP (Antigravity Profiles)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-01

### Added
- Modular Python 3.10+ package (`src/ap/`) with `ap` CLI entry point via `pyproject.toml`.
- Windows-first native support (`WindowsAdapter`) for Windows 10/11, Windows Terminal, PowerShell 5.1/7+, and Command Prompt without Bash or symlink requirements.
- Linux (`LinuxAdapter`) and macOS (`MacOSAdapter`) platform adapters.
- Profile lifecycle management (`add`, `list`, `status`, `info`, `rename`, `duplicate`, `delete`, `use`).
- Transactional account switching (`ap switch <profile>`) with `cwd` preservation, `shell=False` direct process execution, and safe argument forwarding (`-- <args...>`).
- OS-native credential storage via `keyring` (`ap.antigravity-profiles` namespace) with exclusive global auth locking (`msvcrt.locking` / `fcntl.flock`) and crash recovery (`active_tx.json`).
- Quota and usage monitoring (`usage`, `quota`, `limits`) with caching, 401 refresh, and explicit `live`/`cached`/`stale`/`unavailable` indicators.
- Authentication commands (`login`, `logout`, `reset-auth`), diagnostics (`doctor`), configuration (`config`, `where`, `logs`), backups (`backup`, `restore`), and non-destructive legacy AGYP migration (`migrate`).
- Interactive terminal dashboard and selector built with Rich and Prompt Toolkit (`--plain`, `--no-color`, `--json`).
- Automated `pytest` suite, `ruff` linting, and GitHub Actions CI workflow.
