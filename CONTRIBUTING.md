# Contributing to AP (Antigravity Profiles)

Thank you for your interest in contributing to **AP (Antigravity Profiles)**!

## Development Setup

```powershell
git clone https://github.com/goravgumber/antigravity-profiles.git
cd antigravity-profiles
python -m pip install -e ".[dev]"
```

## Code Quality & Testing

Before opening a pull request, verify linting, bytecode compilation, and all tests pass:

```powershell
ruff check src tests
python -m compileall -q src
python -m pytest -v
```

### Engineering Standards

- Keep OS-specific logic isolated inside `src/ap/platforms/`.
- Never log, print, or commit OAuth tokens, refresh tokens, JWTs, or client secrets.
- Never use `shell=True` or Bash scripts for Windows process execution.
- Add unit or integration tests for new commands, platform behavior, or bug fixes.
- Keep documentation (`README.md` and `docs/`) synchronized with actual CLI behavior.

## Pull Request Guidelines

1. Fork the repository and create a focused branch from `main`.
2. Ensure `ruff check src tests` and `python -m pytest -v` pass cleanly.
3. Describe the motivation, behavioral changes, and platforms tested in your PR description.

## Security Reporting

If you discover a security issue (such as credential leakage, path traversal, or lock bypass), please do **not** open a public issue with exploit details or real tokens. Report it privately to the maintainer (**Gorav Gumber**, `https://github.com/goravgumber`) so it can be addressed before public disclosure.
