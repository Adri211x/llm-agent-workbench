"""Project adapter for the reusable metrics collector."""

from __future__ import annotations

from config import (
    API_BASE_URL,
    CLEANUP_EVERY_CYCLES,
    DATA_RETENTION_DAYS,
    LOG_DIR,
    WORKSPACE_DIR,
)
from core.collector import MetricsCollector
from db import metrics_db

collector = MetricsCollector(
    metrics_db,
    api_base_url=API_BASE_URL,
    log_dir=LOG_DIR,
    workspace_dir=WORKSPACE_DIR,
    data_retention_days=DATA_RETENTION_DAYS,
    cleanup_every_cycles=CLEANUP_EVERY_CYCLES,
)

__all__ = ["MetricsCollector", "collector"]
