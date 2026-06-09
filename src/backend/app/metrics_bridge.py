"""Puente opcional hacia la base de datos de métricas (data/metrics/metrics.db).

Nunca debe romper la API si el módulo de métricas no está disponible.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, TypeVar

logger = logging.getLogger(__name__)

_METRICS_ROOT = Path(__file__).resolve().parent.parent.parent / "metrics"
_db: Any | None = None
_load_failed = False

T = TypeVar("T")


def normalize_endpoint(path: str) -> str:
    """Agrupa rutas dinámicas para que el dashboard no fragmente por filename."""
    if path.startswith("/api/documents/") and path != "/api/documents/upload":
        return "/api/documents/{filename}"
    return path


def _recording_enabled() -> bool:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    env_flag = os.environ.get("METRICS_ENABLED")
    if env_flag is not None:
        return env_flag.strip().lower() not in {"0", "false", "no", "off"}
    try:
        from app.config import settings

        return settings.metrics_enabled
    except ImportError:
        return True


def _get_db() -> Any | None:
    global _db, _load_failed
    if _load_failed:
        return None
    if _db is not None:
        return _db
    if not (_METRICS_ROOT / "db.py").exists():
        _load_failed = True
        return None
    try:
        root = str(_METRICS_ROOT)
        if root not in sys.path:
            sys.path.insert(0, root)
        from db import metrics_db  # type: ignore[import-not-found]

        _db = metrics_db
        return _db
    except Exception as exc:
        logger.debug("Metrics bridge unavailable: %s", exc)
        _load_failed = True
        return None


def _safe(action: Callable[[Any], T]) -> T | None:
    if not _recording_enabled():
        return None
    db = _get_db()
    if db is None:
        return None
    try:
        return action(db)
    except Exception as exc:
        logger.debug("Metrics write failed: %s", exc)
        return None


@contextmanager
def measure_ms() -> Iterator[list[float]]:
    """Context manager que guarda elapsed ms en container[0]."""
    container = [0.0]
    start = time.perf_counter()
    try:
        yield container
    finally:
        container[0] = (time.perf_counter() - start) * 1000


def record_request(
    endpoint: str,
    method: str,
    status_code: int,
    latency_ms: float,
    *,
    request_size: int = 0,
    response_size: int = 0,
) -> None:
    endpoint = normalize_endpoint(endpoint)
    _safe(
        lambda db: db.add_request(
            endpoint=endpoint,
            method=method,
            status_code=status_code,
            latency_ms=latency_ms,
            request_size=request_size,
            response_size=response_size,
        )
    )


def record_agent_iteration(
    request_id: str,
    iteration: int,
    tool_name: str | None,
    tool_latency_ms: float,
    llm_latency_ms: float,
    success: bool,
    error_message: str | None = None,
) -> None:
    _safe(
        lambda db: db.add_agent_iteration(
            request_id=request_id,
            iteration=iteration,
            tool_name=tool_name,
            tool_latency_ms=tool_latency_ms,
            llm_latency_ms=llm_latency_ms,
            success=success,
            error_message=error_message,
        )
    )


def record_security(metric_type: str, endpoint: str | None = None, details: str | None = None) -> None:
    if endpoint:
        endpoint = normalize_endpoint(endpoint)
    _safe(lambda db: db.add_security_metric(metric_type, endpoint, details))


def record_pdf(
    filename: str,
    size_bytes: int,
    extraction_time_ms: float,
    page_count: int,
    success: bool,
) -> None:
    _safe(
        lambda db: db.add_pdf_metric(
            filename=filename,
            size_bytes=size_bytes,
            extraction_time_ms=extraction_time_ms,
            page_count=page_count,
            success=success,
        )
    )
