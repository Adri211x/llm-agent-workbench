"""Tests para el puente de métricas."""

import pytest

from app.metrics_bridge import normalize_endpoint, record_request


def test_normalize_endpoint_groups_document_paths():
    assert normalize_endpoint("/api/documents/informe.pdf") == "/api/documents/{filename}"
    assert normalize_endpoint("/api/documents/upload") == "/api/documents/upload"
    assert normalize_endpoint("/api/chat") == "/api/chat"


def test_record_request_skipped_when_disabled(monkeypatch):
    monkeypatch.setattr("app.metrics_bridge._recording_enabled", lambda: False)

    def boom():
        raise AssertionError("db should not be loaded")

    monkeypatch.setattr("app.metrics_bridge._get_db", boom)
    record_request("/api/health", "GET", 200, 1.0)


def test_record_request_normalizes_path(monkeypatch):
    monkeypatch.delenv("METRICS_ENABLED", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    captured: list[str] = []

    class FakeDB:
        def add_request(self, *, endpoint, method, status_code, latency_ms, **kwargs):
            captured.append(endpoint)

    monkeypatch.setattr("app.metrics_bridge._get_db", lambda: FakeDB())
    monkeypatch.setattr("app.metrics_bridge._recording_enabled", lambda: True)

    record_request("/api/documents/test.pdf", "DELETE", 404, 2.0)
    assert captured == ["/api/documents/{filename}"]
