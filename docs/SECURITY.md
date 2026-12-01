# Security Design

## Credential Storage

- Per-profile OAuth tokens are stored in the OS native credential store (`keyring`) under `service="ap.antigravity-profiles"`, `username="profile:<name>"`.
- AP does **not** fall back to plaintext files if no secure credential backend is available; it raises `CredentialStoreUnavailableError` and reports the issue in `ap doctor`.
- Backups created by `ap backup` exclude token files (`antigravity-oauth-token`, `oauth_creds.json`, `google_accounts.json`, `keyring_token.json`).

## Account Ownership & Merging

- `safe_merge_token` verifies that any newly observed token matches the profile's bound email before saving, preventing cross-account contamination.
- Existing `refresh_token` and `id_token` fields are preserved across access-token refreshes.

## Transactional Global Lock

- Because `agy` uses a single global keyring entry (`gemini:antigravity`), `ap switch` acquires an exclusive lock (`auth.lock`) and journals the previous global credential in `backup:previous_global` before swapping.
- On normal exit or crash recovery, AP restores the previous global credential.

## Filesystem & Logging Hygiene

- Metadata and config files use atomic temp-file writes (`os.replace`) with user-only permissions (`0o600` / `0o700` on POSIX; `icacls` user-only ACLs on Windows).
- `ap.log` passes through a regex secret-redacting filter (`Bearer`, `access_token`, `refresh_token`, `id_token`, `GOCSPX-*`).
- Profile names reject path traversal (`..`, `/`, `\`) and Windows reserved device names (`CON`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`).
