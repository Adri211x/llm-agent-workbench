"""Configuración del servicio de métricas (variables de entorno)."""

from __future__ import annotations

import os
from pathlib import Path

METRICS_ROOT = Path(__file__).resolve().parent
SRC_ROOT = METRICS_ROOT.parent
PROJECT_ROOT = SRC_ROOT.parent

METRICS_HOST = os.environ.get("METRICS_HOST", "127.0.0.1")
METRICS_PORT = int(os.environ.get("METRICS_PORT", "8002"))
API_BASE_URL = os.environ.get("METRICS_API_URL", "http://127.0.0.1:8000").rstrip("/")
COLLECTION_INTERVAL = int(os.environ.get("METRICS_COLLECTION_INTERVAL", "60"))
DATA_RETENTION_DAYS = int(os.environ.get("METRICS_DATA_RETENTION_DAYS", "30"))
CLEANUP_EVERY_CYCLES = int(os.environ.get("METRICS_CLEANUP_EVERY_CYCLES", "60"))

WORKSPACE_DIR = Path(
    os.environ.get("METRICS_WORKSPACE_DIR", str(PROJECT_ROOT / "workspace"))
).resolve()
LOG_DIR = Path(os.environ.get("METRICS_LOG_DIR", str(PROJECT_ROOT / "logs" / "back"))).resolve()
DB_PATH = Path(os.environ.get("METRICS_DB_PATH", str(PROJECT_ROOT / "data" / "metrics" / "metrics.db"))).resolve()
