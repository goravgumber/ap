# Migrating from AGYP to AP

AP supports non-destructive migration from legacy `~/agyp-profiles/` directories.

## Preview Migration (Dry Run)

```powershell
ap migrate --dry-run
```

This lists every profile found in `~/agyp-profiles/`, its detected email, whether a `keyring_token.json` exists, and whether a destination profile already exists in AP.

## Run Migration

```powershell
ap migrate
```

AP will:
1. Ask for confirmation (unless `--yes` is passed).
2. Copy `.gemini/` and `.agy_accounts/` into `<AP_DATA>/profiles/<name>/home/`.
3. Import `keyring_token.json` (or `.bak`) into your OS credential store under `ap.antigravity-profiles`.
4. Create `<AP_DATA>/profiles/<name>/profile.json` from `.meta/<name>.json`.

Existing AP profiles are skipped unless `--overwrite` is explicitly passed.

## Rollback & Recovery

Your original `~/agyp-profiles/` directory is **never** modified or deleted by `ap migrate`. If you want to revert, simply continue using `~/agyp-profiles/` or delete the newly created profile in AP with `ap delete <name>`.
