"""Tests del monitor de logs (dashboard, API REST y websocket)."""

import json

from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from log_ui.backend.log_viewer import app


def test_dashboard_returns_html():
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200


def test_dashboard_returns_404_when_template_missing(monkeypatch, tmp_path):
    monkeypatch.setattr("log_ui.backend.log_viewer.LOG_UI_DIR", tmp_path)
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 404


def test_api_logs_returns_payload_shape():
    client = TestClient(app)
    response = client.get("/api/logs")
    assert response.status_code == 200
    data = response.json()
    assert "entries" in data
    assert "log_file" in data


def test_api_logs_clear(monkeypatch):
    monkeypatch.setattr("log_ui.backend.log_viewer._request_main_clear_logs", lambda: True)
    monkeypatch.setattr("log_ui.backend.log_viewer.clear_log_files_on_disk", lambda *a, **k: (1, 0))
    client = TestClient(app)
    response = client.post("/api/logs/clear")
    assert response.status_code == 200
    assert response.json()["message"] == "Logs limpiados"


def test_websocket_streams_logs(monkeypatch):
    monkeypatch.setattr(
        "log_ui.backend.log_viewer.log_hub.read_from_file",
        lambda limit=200: [{"message": "prueba"}],
    )

    async def fake_sleep(seconds):
        raise WebSocketDisconnect(code=1000)

    monkeypatch.setattr("log_ui.core.viewer.asyncio.sleep", fake_sleep)

    client = TestClient(app)
    with client.websocket_connect("/ws/logs") as websocket:
        message = websocket.receive_text()
        payload = json.loads(message)
        assert payload["type"] == "logs"
        assert payload["entries"][0]["message"] == "prueba"
