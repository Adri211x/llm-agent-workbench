"""Fixtures compartidas para la suite de tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC_ROOT = Path(__file__).resolve().parents[2]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from app.main import app


@pytest.fixture(autouse=True)
def disable_metrics_recording(monkeypatch):
    """Los tests generan 4xx/5xx a propósito; no deben contaminar metrics.db."""
    monkeypatch.setenv("METRICS_ENABLED", "0")


@pytest.fixture(autouse=True)
def fast_llm_health_check(monkeypatch):
    """Evita llamadas reales al LLM en tests (health check tarda hasta 60s sin esto)."""
    import app.main as main_module

    main_module._health_cache = None

    async def fake_reachable() -> bool:
        return True

    monkeypatch.setattr("app.main.llm_client.is_reachable", fake_reachable)


# Fixture: proporciona cliente FastAPI para tests
@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


# Fixture: proporciona directorio temporal aislado para tests de escritura
@pytest.fixture
def workspace_tmp(tmp_path, monkeypatch):
    """Workspace aislado para tests que escriben archivos."""
    monkeypatch.setattr("app.config.settings.workspace_dir", str(tmp_path))
    monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(tmp_path))
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    return tmp_path


# Fixture: proporciona contenido binario mínimo de PDF válido
@pytest.fixture
def minimal_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
