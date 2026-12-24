from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for AgentOS 2.1 W1/W2/W3."""

    model_config = SettingsConfigDict(env_prefix="AGENTOS_", extra="ignore")

    database_app_url: str | None = None
    database_worker_url: str | None = None
    database_admin_url: str | None = None
    snapshot_path: Path = REPO_ROOT / "data" / "public" / "fastapi-releases.json"
    plan_path: Path = REPO_ROOT / "docs" / "plan.json"
    token_ttl_hours: int = 24
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    db_pool_size: int = 5
    db_max_overflow: int = 5
    worker_lease_seconds: int = 10
    worker_heartbeat_interval_seconds: float = 3.0
    worker_poll_interval_seconds: float = 0.1
    artifact_storage_dir: Path | None = None
    artifact_max_bytes: int = Field(default=10_485_760, gt=0)
    tool_max_output_bytes: int = Field(default=4096, gt=0)
    policy_version: Literal["w3.2-default-deny-v1"] = "w3.2-default-deny-v1"

    def resolve_artifact_storage_dir(self) -> Path:
        """Resolve the artifact storage directory outside REPO_ROOT."""
        if self.artifact_storage_dir is not None:
            candidate = self.artifact_storage_dir.expanduser().resolve()
        elif os.name == "nt":
            local_app_data = os.environ.get("LOCALAPPDATA")
            base = (
                Path(local_app_data)
                if local_app_data and local_app_data.strip()
                else Path.home() / "AppData" / "Local"
            )
            candidate = (base / "AgentOS" / "artifacts").resolve()
        else:
            candidate = (Path.home() / ".local" / "share" / "agentos" / "artifacts").resolve()

        repo_root = REPO_ROOT.resolve()
        # Guard against container layouts where /app/app/config.py collapses parents[2] to '/'.
        if repo_root != repo_root.parent and candidate.is_relative_to(repo_root):
            raise ValueError(
                f"AGENTOS_ARTIFACT_STORAGE_DIR must not be inside REPO_ROOT ({repo_root}): {candidate}"
            )
        return candidate

    def require_database_app_url(self) -> str:
        """Return the least-privilege app DB URL or fail clearly if unset."""
        if not self.database_app_url or not self.database_app_url.strip():
            raise RuntimeError("AGENTOS_DATABASE_APP_URL must be set.")
        return self.database_app_url

    def require_database_worker_url(self) -> str:
        """Return the least-privilege worker DB URL or fail clearly if unset."""
        if not self.database_worker_url or not self.database_worker_url.strip():
            raise RuntimeError("AGENTOS_DATABASE_WORKER_URL must be set.")
        return self.database_worker_url

    def require_database_admin_url(self) -> str:
        """Return the admin/migration DB URL or fail clearly if unset."""
        if not self.database_admin_url or not self.database_admin_url.strip():
            raise RuntimeError("AGENTOS_DATABASE_ADMIN_URL must be set.")
        return self.database_admin_url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings loaded from environment variables."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear the cached Settings instance (for tests that mutate env vars)."""
    get_settings.cache_clear()
