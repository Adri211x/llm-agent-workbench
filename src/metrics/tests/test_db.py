"""Tests for metrics database."""

import tempfile
from pathlib import Path

import pytest

from db import MetricsDB


@pytest.fixture
def db(tmp_path: Path) -> MetricsDB:
    return MetricsDB(db_path=tmp_path / "test_metrics.db")


def test_add_and_get_request_stats(db: MetricsDB) -> None:
    db.add_request("/api/chat", "POST", 200, 120.5)
    db.add_request("/api/chat", "POST", 500, 80.0)
    db.add_request("/api/health", "GET", 400, 5.0)

    stats = db.get_request_stats(hours_back=24)
    assert stats["total_requests"] == 3
    assert stats["client_error_count"] == 1
    assert stats["server_error_count"] == 1
    assert stats["error_rate"] == pytest.approx(33.33, abs=0.1)


def test_endpoint_breakdown(db: MetricsDB) -> None:
    db.add_request("/api/chat", "POST", 200, 100.0)
    db.add_request("/api/chat", "POST", 200, 200.0)

    breakdown = db.get_endpoint_breakdown(hours_back=24)
    assert len(breakdown) == 1
    assert breakdown[0]["endpoint"] == "/api/chat"
    assert breakdown[0]["request_count"] == 2
    assert breakdown[0]["avg_latency_ms"] == 150.0


def test_agent_stats_and_tools(db: MetricsDB) -> None:
    db.add_agent_iteration("req1", 1, "web_search", 50.0, 300.0, True)
    db.add_agent_iteration("req1", 2, None, 0.0, 200.0, True)

    stats = db.get_agent_stats(hours_back=24)
    assert stats["total_iterations"] == 2
    assert stats["total_requests"] == 1
    assert stats["top_tools"][0]["tool_name"] == "web_search"


def test_system_metrics_latest(db: MetricsDB) -> None:
    db.add_system_metric("cpu_usage_percent", 42.0, "%")
    db.add_system_metric("cpu_usage_percent", 55.0, "%")

    system = db.get_system_metrics(hours_back=24)
    assert system["cpu_usage_percent"]["value"] == 55.0
    assert system["cpu_usage_percent"]["unit"] == "%"


def test_cleanup_old_data(db: MetricsDB) -> None:
    db.add_request("/api/health", "GET", 200, 1.0)
    db.cleanup_old_data(days_to_keep=30)
    stats = db.get_request_stats(hours_back=24)
    assert stats["total_requests"] == 1


def test_dashboard_snapshot_single_connection(db: MetricsDB) -> None:
    db.add_request("/api/chat", "POST", 200, 50.0)
    db.add_agent_iteration("r1", 1, "calculator", 10.0, 100.0, True)
    db.add_system_metric("cpu_usage_percent", 33.0, "%")

    snap = db.get_dashboard_snapshot(hours_back=24)
    assert snap["requests"]["overall"]["total_requests"] == 1
    assert snap["agent"]["total_iterations"] == 1
    assert snap["system"]["cpu_usage_percent"]["value"] == 33.0


def test_batch_system_metrics(db: MetricsDB) -> None:
    db.add_system_metrics(
        [
            ("cpu_usage_percent", 10.0, "%"),
            ("memory_usage_percent", 20.0, "%"),
        ]
    )
    system = db.get_system_metrics(hours_back=24)
    assert len(system) == 2
