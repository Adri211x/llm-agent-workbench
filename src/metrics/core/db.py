"""SQLite metrics database manager."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    endpoint TEXT NOT NULL,
    method TEXT NOT NULL,
    status_code INTEGER,
    latency_ms REAL,
    request_size INTEGER,
    response_size INTEGER
);
CREATE TABLE IF NOT EXISTS agent_iterations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    request_id TEXT,
    iteration INTEGER,
    tool_name TEXT,
    tool_latency_ms REAL,
    llm_latency_ms REAL,
    success BOOLEAN,
    error_message TEXT
);
CREATE TABLE IF NOT EXISTS pdf_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    filename TEXT NOT NULL,
    size_bytes INTEGER,
    extraction_time_ms REAL,
    page_count INTEGER,
    success BOOLEAN
);
CREATE TABLE IF NOT EXISTS llm_health (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    provider TEXT NOT NULL,
    is_reachable BOOLEAN,
    latency_ms REAL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS security_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    metric_type TEXT NOT NULL,
    endpoint TEXT,
    details TEXT
);
CREATE TABLE IF NOT EXISTS system_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    metric_type TEXT NOT NULL,
    value REAL,
    unit TEXT
);
"""

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_requests_timestamp ON requests(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_requests_endpoint ON requests(endpoint)",
    "CREATE INDEX IF NOT EXISTS idx_agent_iterations_timestamp ON agent_iterations(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_pdf_metrics_timestamp ON pdf_metrics(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_llm_health_timestamp ON llm_health(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_security_metrics_timestamp ON security_metrics(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_system_metrics_timestamp ON system_metrics(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_system_metrics_type_id ON system_metrics(metric_type, id)",
)


class MetricsDB:
    """Thread-safe SQLite metrics database."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                if write:
                    conn.commit()
            finally:
                conn.close()

    @staticmethod
    def _since_param(hours_back: int) -> str:
        return f"-{hours_back} hours"

    def _init_db(self) -> None:
        with self._connection(write=True) as conn:
            conn.executescript(_SCHEMA)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA cache_size=-64000")
            conn.execute("PRAGMA temp_store=MEMORY")
            for stmt in _INDEXES:
                conn.execute(stmt)

    def add_request(
        self,
        endpoint: str,
        method: str,
        status_code: int,
        latency_ms: float,
        request_size: int = 0,
        response_size: int = 0,
    ) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO requests (endpoint, method, status_code, latency_ms, request_size, response_size)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (endpoint, method, status_code, latency_ms, request_size, response_size),
            )

    def add_agent_iteration(
        self,
        request_id: str,
        iteration: int,
        tool_name: str | None,
        tool_latency_ms: float,
        llm_latency_ms: float,
        success: bool,
        error_message: str | None = None,
    ) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO agent_iterations
                (request_id, iteration, tool_name, tool_latency_ms, llm_latency_ms, success, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (request_id, iteration, tool_name, tool_latency_ms, llm_latency_ms, success, error_message),
            )

    def add_pdf_metric(
        self,
        filename: str,
        size_bytes: int,
        extraction_time_ms: float,
        page_count: int,
        success: bool,
    ) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO pdf_metrics (filename, size_bytes, extraction_time_ms, page_count, success)
                VALUES (?, ?, ?, ?, ?)
                """,
                (filename, size_bytes, extraction_time_ms, page_count, success),
            )

    def add_llm_health(
        self,
        provider: str,
        is_reachable: bool,
        latency_ms: float | None = None,
        error: str | None = None,
    ) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO llm_health (provider, is_reachable, latency_ms, error)
                VALUES (?, ?, ?, ?)
                """,
                (provider, is_reachable, latency_ms, error),
            )

    def add_security_metric(
        self,
        metric_type: str,
        endpoint: str | None = None,
        details: str | None = None,
    ) -> None:
        with self._connection(write=True) as conn:
            conn.execute(
                """
                INSERT INTO security_metrics (metric_type, endpoint, details)
                VALUES (?, ?, ?)
                """,
                (metric_type, endpoint, details),
            )

    def add_system_metric(self, metric_type: str, value: float, unit: str) -> None:
        self.add_system_metrics([(metric_type, value, unit)])

    def add_system_metrics(self, items: list[tuple[str, float, str]]) -> None:
        if not items:
            return
        with self._connection(write=True) as conn:
            conn.executemany(
                "INSERT INTO system_metrics (metric_type, value, unit) VALUES (?, ?, ?)",
                items,
            )

    @classmethod
    def _row_request_stats(cls, row: sqlite3.Row | None) -> dict[str, Any]:
        total = (row["total_requests"] if row else 0) or 0
        client_errors = (row["client_error_count"] if row else 0) or 0
        server_errors = (row["server_error_count"] if row else 0) or 0
        return {
            "total_requests": total,
            "avg_latency_ms": round((row["avg_latency"] if row else 0) or 0, 2),
            "min_latency_ms": round((row["min_latency"] if row else 0) or 0, 2),
            "max_latency_ms": round((row["max_latency"] if row else 0) or 0, 2),
            "client_error_count": client_errors,
            "server_error_count": server_errors,
            "error_count": client_errors + server_errors,
            "error_rate": round(server_errors / max(total, 1) * 100, 2),
        }

    @classmethod
    def _fetch_request_stats(
        cls,
        conn: sqlite3.Connection,
        since: str,
        endpoint: str | None = None,
    ) -> dict[str, Any]:
        params: list[Any] = [since]
        endpoint_filter = ""
        if endpoint:
            endpoint_filter = " AND endpoint = ?"
            params.append(endpoint)
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) as total_requests,
                AVG(latency_ms) as avg_latency,
                MIN(latency_ms) as min_latency,
                MAX(latency_ms) as max_latency,
                SUM(CASE WHEN status_code >= 400 AND status_code < 500 THEN 1 ELSE 0 END) as client_error_count,
                SUM(CASE WHEN status_code >= 500 THEN 1 ELSE 0 END) as server_error_count
            FROM requests
            WHERE timestamp > datetime('now', ?){endpoint_filter}
            """,
            params,
        ).fetchone()
        return cls._row_request_stats(row)

    @staticmethod
    def _fetch_endpoint_breakdown(conn: sqlite3.Connection, since: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT
                endpoint,
                COUNT(*) as request_count,
                AVG(latency_ms) as avg_latency_ms,
                MAX(latency_ms) as max_latency_ms,
                SUM(CASE WHEN status_code >= 400 AND status_code < 500 THEN 1 ELSE 0 END) as client_error_count,
                SUM(CASE WHEN status_code >= 500 THEN 1 ELSE 0 END) as server_error_count
            FROM requests
            WHERE timestamp > datetime('now', ?)
            GROUP BY endpoint
            ORDER BY request_count DESC
            """,
            (since,),
        ).fetchall()
        return [
            {
                "endpoint": row["endpoint"],
                "request_count": row["request_count"],
                "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
                "max_latency_ms": round(row["max_latency_ms"] or 0, 2),
                "client_error_count": row["client_error_count"] or 0,
                "server_error_count": row["server_error_count"] or 0,
                "error_count": (row["client_error_count"] or 0) + (row["server_error_count"] or 0),
            }
            for row in rows
        ]

    @staticmethod
    def _fetch_agent_stats(conn: sqlite3.Connection, since: str) -> dict[str, Any]:
        row = conn.execute(
            """
            SELECT
                COUNT(*) as total_iterations,
                COUNT(DISTINCT request_id) as total_requests,
                AVG(iteration) as avg_iterations_per_request,
                MAX(iteration) as max_iterations_in_request,
                AVG(tool_latency_ms) as avg_tool_latency_ms,
                AVG(llm_latency_ms) as avg_llm_latency_ms,
                SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as successful_iterations
            FROM agent_iterations
            WHERE timestamp > datetime('now', ?)
            """,
            (since,),
        ).fetchone()
        tool_rows = conn.execute(
            """
            SELECT tool_name, COUNT(*) as usage_count, AVG(tool_latency_ms) as avg_latency_ms
            FROM agent_iterations
            WHERE timestamp > datetime('now', ?) AND tool_name IS NOT NULL
            GROUP BY tool_name
            ORDER BY usage_count DESC
            LIMIT 20
            """,
            (since,),
        ).fetchall()

        total_iter = row["total_iterations"] or 0
        success_iter = row["successful_iterations"] or 0
        return {
            "total_iterations": total_iter,
            "total_requests": row["total_requests"] or 0,
            "avg_iterations_per_request": round(row["avg_iterations_per_request"] or 0, 2),
            "max_iterations_in_request": row["max_iterations_in_request"] or 0,
            "avg_tool_latency_ms": round(row["avg_tool_latency_ms"] or 0, 2),
            "avg_llm_latency_ms": round(row["avg_llm_latency_ms"] or 0, 2),
            "success_rate": round(success_iter / max(total_iter, 1) * 100, 2),
            "top_tools": [
                {
                    "tool_name": tool_row["tool_name"],
                    "usage_count": tool_row["usage_count"],
                    "avg_latency_ms": round(tool_row["avg_latency_ms"] or 0, 2),
                }
                for tool_row in tool_rows
            ],
        }

    @staticmethod
    def _fetch_llm_health(conn: sqlite3.Connection, since: str) -> dict[str, Any]:
        rows = conn.execute(
            """
            SELECT
                provider,
                COUNT(*) as total_checks,
                SUM(CASE WHEN is_reachable = 1 THEN 1 ELSE 0 END) as reachable_count,
                AVG(latency_ms) as avg_latency_ms
            FROM llm_health
            WHERE timestamp > datetime('now', ?)
            GROUP BY provider
            """,
            (since,),
        ).fetchall()
        providers = []
        for row in rows:
            total = row["total_checks"]
            reachable = row["reachable_count"] or 0
            providers.append(
                {
                    "provider": row["provider"],
                    "uptime": round(reachable / max(total, 1) * 100, 2),
                    "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
                    "total_checks": total,
                }
            )
        return {"providers": providers}

    @staticmethod
    def _fetch_security_summary(conn: sqlite3.Connection, since: str) -> dict[str, int]:
        rows = conn.execute(
            """
            SELECT metric_type, COUNT(*) as count
            FROM security_metrics
            WHERE timestamp > datetime('now', ?)
            GROUP BY metric_type
            """,
            (since,),
        ).fetchall()
        return {row["metric_type"]: row["count"] for row in rows}

    @staticmethod
    def _fetch_system_metrics(conn: sqlite3.Connection, since: str) -> dict[str, dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT s.metric_type, s.value, s.unit, s.timestamp as last_seen
            FROM system_metrics s
            INNER JOIN (
                SELECT metric_type, MAX(id) as max_id
                FROM system_metrics
                WHERE timestamp > datetime('now', ?)
                GROUP BY metric_type
            ) latest ON s.id = latest.max_id
            """,
            (since,),
        ).fetchall()
        return {
            row["metric_type"]: {
                "value": row["value"],
                "unit": row["unit"],
                "last_seen": row["last_seen"],
            }
            for row in rows
        }

    def get_request_stats(self, endpoint: str | None = None, hours_back: int = 24) -> dict[str, Any]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_request_stats(conn, since, endpoint)

    def get_endpoint_breakdown(self, hours_back: int = 24) -> list[dict[str, Any]]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_endpoint_breakdown(conn, since)

    def get_agent_stats(self, hours_back: int = 24) -> dict[str, Any]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_agent_stats(conn, since)

    def get_llm_health(self, hours_back: int = 24) -> dict[str, Any]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_llm_health(conn, since)

    def get_security_summary(self, hours_back: int = 24) -> dict[str, int]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_security_summary(conn, since)

    def get_system_metrics(self, hours_back: int = 24) -> dict[str, dict[str, Any]]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            return self._fetch_system_metrics(conn, since)

    def get_request_timeseries(self, hours_back: int = 24, bucket_minutes: int = 5) -> list[dict[str, Any]]:
        since = self._since_param(hours_back)
        bucket_seconds = max(bucket_minutes, 1) * 60
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    datetime((strftime('%s', timestamp) / ?) * ?, 'unixepoch') as bucket,
                    COUNT(*) as request_count,
                    AVG(latency_ms) as avg_latency_ms,
                    SUM(CASE WHEN status_code >= 400 AND status_code < 500 THEN 1 ELSE 0 END) as client_errors,
                    SUM(CASE WHEN status_code >= 500 THEN 1 ELSE 0 END) as server_errors
                FROM requests
                WHERE timestamp > datetime('now', ?)
                GROUP BY bucket
                ORDER BY bucket
                """,
                (bucket_seconds, bucket_seconds, since),
            ).fetchall()
        return [
            {
                "bucket": row["bucket"],
                "request_count": row["request_count"],
                "avg_latency_ms": round(row["avg_latency_ms"] or 0, 2),
                "client_errors": row["client_errors"] or 0,
                "server_errors": row["server_errors"] or 0,
            }
            for row in rows
        ]

    def get_system_history(
        self,
        metric_types: tuple[str, ...] = (
            "cpu_usage_percent",
            "memory_usage_percent",
            "system_disk_usage_percent",
            "logs_disk_usage_mb",
        ),
        hours_back: int = 24,
        limit: int = 240,
    ) -> dict[str, list[dict[str, Any]]]:
        if not metric_types:
            return {}
        since = self._since_param(hours_back)
        placeholders = ",".join("?" for _ in metric_types)
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT metric_type, timestamp, value, unit
                FROM system_metrics
                WHERE timestamp > datetime('now', ?)
                  AND metric_type IN ({placeholders})
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                [since, *metric_types, limit * len(metric_types)],
            ).fetchall()

        history: dict[str, list[dict[str, Any]]] = {metric: [] for metric in metric_types}
        for row in reversed(rows):
            history.setdefault(row["metric_type"], []).append(
                {"timestamp": row["timestamp"], "value": row["value"], "unit": row["unit"]}
            )
        return history

    def get_recent_errors(self, hours_back: int = 24, limit: int = 20) -> list[dict[str, Any]]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            rows = conn.execute(
                """
                SELECT timestamp, endpoint, method, status_code, latency_ms
                FROM requests
                WHERE timestamp > datetime('now', ?) AND status_code >= 400
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (since, limit),
            ).fetchall()
        return [
            {
                "timestamp": row["timestamp"],
                "endpoint": row["endpoint"],
                "method": row["method"],
                "status_code": row["status_code"],
                "latency_ms": round(row["latency_ms"] or 0, 2),
            }
            for row in rows
        ]

    def get_pdf_stats(self, hours_back: int = 24) -> dict[str, Any]:
        since = self._since_param(hours_back)
        with self._connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) as total_extractions,
                    SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END) as successful_extractions,
                    AVG(extraction_time_ms) as avg_extraction_time_ms,
                    AVG(page_count) as avg_page_count,
                    SUM(size_bytes) as total_size_bytes
                FROM pdf_metrics
                WHERE timestamp > datetime('now', ?)
                """,
                (since,),
            ).fetchone()
            recent = conn.execute(
                """
                SELECT timestamp, filename, size_bytes, extraction_time_ms, page_count, success
                FROM pdf_metrics
                WHERE timestamp > datetime('now', ?)
                ORDER BY timestamp DESC
                LIMIT 10
                """,
                (since,),
            ).fetchall()

        total = (row["total_extractions"] if row else 0) or 0
        successful = (row["successful_extractions"] if row else 0) or 0
        return {
            "total_extractions": total,
            "success_rate": round(successful / max(total, 1) * 100, 2),
            "avg_extraction_time_ms": round((row["avg_extraction_time_ms"] if row else 0) or 0, 2),
            "avg_page_count": round((row["avg_page_count"] if row else 0) or 0, 2),
            "total_size_mb": round(((row["total_size_bytes"] if row else 0) or 0) / (1024 * 1024), 2),
            "recent": [
                {
                    "timestamp": item["timestamp"],
                    "filename": item["filename"],
                    "size_bytes": item["size_bytes"],
                    "extraction_time_ms": round(item["extraction_time_ms"] or 0, 2),
                    "page_count": item["page_count"],
                    "success": bool(item["success"]),
                }
                for item in recent
            ],
        }

    def get_dashboard_snapshot(self, hours_back: int = 24) -> dict[str, Any]:
        """Una sola conexión para todo el dashboard (menos lock/contention)."""
        since = self._since_param(hours_back)
        with self._connection() as conn:
            snapshot = {
                "requests": {
                    "overall": self._fetch_request_stats(conn, since),
                    "by_endpoint": self._fetch_endpoint_breakdown(conn, since),
                },
                "agent": self._fetch_agent_stats(conn, since),
                "llm": self._fetch_llm_health(conn, since),
                "security": self._fetch_security_summary(conn, since),
                "system": self._fetch_system_metrics(conn, since),
            }
        bucket_minutes = 1 if hours_back <= 3 else 5 if hours_back <= 24 else 30
        snapshot["requests"]["timeseries"] = self.get_request_timeseries(
            hours_back=hours_back,
            bucket_minutes=bucket_minutes,
        )
        snapshot["requests"]["recent_errors"] = self.get_recent_errors(hours_back=hours_back)
        snapshot["system_history"] = self.get_system_history(hours_back=hours_back)
        snapshot["pdfs"] = self.get_pdf_stats(hours_back=hours_back)
        return snapshot

    def cleanup_old_data(self, days_to_keep: int = 30) -> None:
        cutoff = f"-{days_to_keep} days"
        tables = (
            "requests",
            "agent_iterations",
            "pdf_metrics",
            "llm_health",
            "security_metrics",
            "system_metrics",
        )
        with self._connection(write=True) as conn:
            for table in tables:
                conn.execute(
                    f"DELETE FROM {table} WHERE timestamp < datetime('now', ?)",
                    (cutoff,),
                )

