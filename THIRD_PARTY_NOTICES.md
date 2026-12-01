# Third-Party Notices

## AGYP (Antigravity Profiles Reference Implementation)

**AP (Antigravity Profiles)** was independently designed and built as a modular, Windows-first cross-platform Python application, referencing the original **agyp** project for Antigravity CLI (`agy`) integration details.

Specifically, the following concepts and adapted logic are derived from or informed by **agyp**:

- Antigravity quota endpoint schemas (`retrieveUserQuotaSummary` and `fetchAvailableModels`) and OAuth2 client credential extraction pattern in `src/ap/core/quota_manager.py`.
- Token ownership validation and refresh-token preservation semantics (`safe_merge_token`) in `src/ap/security/secrets.py`.
- `.agy_accounts/<slot>/` pre-seeding and post-session token harvesting logic in `src/ap/core/token_manager.py`.
- Unified-mode `.gemini` state synchronization and legacy `~/agyp-profiles/` directory layout compatibility in `src/ap/core/profile_context.py` and `src/ap/core/migration_manager.py`.

Original **agyp** MIT License and Copyright Notice:

```text
MIT License

Copyright (c) 2026 pr4xh4r (https://github.com/pr4xh4r)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Runtime Dependencies

AP relies on standard open-source Python packages installed separately via `pip` / `pipx` / `uv` (not vendored in this repository): `typer`, `rich`, `prompt-toolkit`, `platformdirs`, and `keyring`. Each remains governed by its respective upstream license.
