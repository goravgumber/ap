"""Dependency container wiring AP core services."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ap.core.config_manager import ConfigManager
from ap.core.migration_manager import MigrationManager
from ap.core.process_manager import ProcessManager
from ap.core.profile_context import ProfileContext
from ap.core.profile_manager import ProfileManager
from ap.core.profile_store import ProfileStore
from ap.core.quota_manager import QuotaManager
from ap.core.recovery_manager import RecoveryManager
from ap.core.session_manager import SessionManager
from ap.core.token_manager import TokenManager
from ap.platforms import get_platform_adapter
from ap.platforms.base import PlatformAdapter
from ap.security.credential_store import CredentialStore, KeyringBackend
from ap.utils.logging import configure_logging
from ap.utils.paths import AppPaths, get_app_paths


@dataclass
class AppContainer:
    """Holds initialized service instances for CLI commands and tests."""

    paths: AppPaths
    platform: PlatformAdapter
    cred_store: CredentialStore
    config_mgr: ConfigManager
    store: ProfileStore
    token_mgr: TokenManager
    profile_mgr: ProfileManager
    recovery_mgr: RecoveryManager
    context: ProfileContext
    process_mgr: ProcessManager
    session_mgr: SessionManager
    quota_mgr: QuotaManager
    migration_mgr: MigrationManager


def build_container(
    data_dir: Path | None = None,
    keyring_backend: KeyringBackend | None = None,
    platform: PlatformAdapter | None = None,
) -> AppContainer:
    paths = get_app_paths(data_dir_override=data_dir)
    configure_logging(paths.log_file)
    plat = platform or get_platform_adapter()
    cred_store = CredentialStore(backend=keyring_backend)
    config_mgr = ConfigManager(paths)
    store = ProfileStore(paths)
    token_mgr = TokenManager(cred_store, store)
    profile_mgr = ProfileManager(paths, store, cred_store, config_mgr, token_mgr)
    recovery_mgr = RecoveryManager(paths, cred_store, store, token_mgr, plat)
    context = ProfileContext(paths, plat)
    process_mgr = ProcessManager()
    session_mgr = SessionManager(
        paths=paths,
        platform=plat,
        config_mgr=config_mgr,
        store=store,
        profile_mgr=profile_mgr,
        cred_store=cred_store,
        token_mgr=token_mgr,
        recovery_mgr=recovery_mgr,
        context=context,
        process_mgr=process_mgr,
    )
    quota_mgr = QuotaManager(store, cred_store, config_mgr, plat)
    migration_mgr = MigrationManager(paths, store, cred_store)

    return AppContainer(
        paths=paths,
        platform=plat,
        cred_store=cred_store,
        config_mgr=config_mgr,
        store=store,
        token_mgr=token_mgr,
        profile_mgr=profile_mgr,
        recovery_mgr=recovery_mgr,
        context=context,
        process_mgr=process_mgr,
        session_mgr=session_mgr,
        quota_mgr=quota_mgr,
        migration_mgr=migration_mgr,
    )
