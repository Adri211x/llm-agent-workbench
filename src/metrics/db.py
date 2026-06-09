"""Project adapter for the reusable metrics database."""

from __future__ import annotations

from config import DB_PATH
from core.db import MetricsDB

metrics_db = MetricsDB(db_path=DB_PATH)

__all__ = ["MetricsDB", "metrics_db"]
