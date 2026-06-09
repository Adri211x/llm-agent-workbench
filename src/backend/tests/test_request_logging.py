"""Tests para el middleware de registro de peticiones."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middleware.request_logging import RequestLoggingMiddleware


def test_request_logging_logs_success(monkeypatch):
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/ok")
    def ok():
        return {"status": "ok"}

    logged = []

    def fake_log(message, *, level=None, category=None, details=None):
        logged.append((message, level, category, details))
        return {}

    monkeypatch.setattr("app.middleware.request_logging.log_hub.log", fake_log)
    monkeypatch.setattr("app.middleware.request_logging.record_request", lambda **_: None)
    client = TestClient(app)

    response = client.get("/ok")
    assert response.status_code == 200
    assert logged
    assert "GET /ok → 200" in logged[0][0]
    assert logged[0][1] == "INFO"


def test_request_logging_logs_error(monkeypatch):
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/boom")
    def boom():
        raise RuntimeError("boom")

    logged = []

    def fake_log(message, *, level=None, category=None, details=None):
        logged.append((message, level, category, details))
        return {}

    monkeypatch.setattr("app.middleware.request_logging.log_hub.log", fake_log)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/boom")
    assert response.status_code == 500
    assert logged
    assert "GET /boom → ERROR" in logged[0][0]
    assert logged[0][1] == "ERROR"
