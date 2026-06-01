from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_BACKOFF = ["10m", "20m", "1h", "3h"]


@dataclass(frozen=True)
class AppConfig:
    host: str = "127.0.0.1"
    port: int = 8080
    db_path: str = "pulsewatch.db"
    api_token: str | None = None
    default_interval_seconds: int = 60
    default_timeout_seconds: int = 10
    default_failure_threshold: int = 10
    default_retention_count: int = 1440
    default_backoff: list[str] = field(default_factory=lambda: list(DEFAULT_BACKOFF))
    default_repeat_after: str = "3h"
    notify_on_recovery: bool = True


def load_config() -> AppConfig:
    return AppConfig(
        host=os.getenv("PULSEWATCH_HOST", os.getenv("WATCHER_HOST", "127.0.0.1")),
        port=int(os.getenv("PULSEWATCH_PORT", os.getenv("WATCHER_PORT", "8080"))),
        db_path=os.getenv("PULSEWATCH_DB_PATH", os.getenv("WATCHER_DB_PATH", "pulsewatch.db")),
        api_token=os.getenv("PULSEWATCH_API_TOKEN", os.getenv("WATCHER_API_TOKEN")),
        default_interval_seconds=int(os.getenv("PULSEWATCH_DEFAULT_INTERVAL_SECONDS", "60")),
        default_timeout_seconds=int(os.getenv("PULSEWATCH_DEFAULT_TIMEOUT_SECONDS", "10")),
        default_failure_threshold=int(os.getenv("PULSEWATCH_DEFAULT_FAILURE_THRESHOLD", "10")),
        default_retention_count=int(os.getenv("PULSEWATCH_DEFAULT_RETENTION_COUNT", "1440")),
    )


def ensure_parent_dir(path: str) -> None:
    parent = Path(path).expanduser().resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
