"""Tests extra para los casos sin cobertura en el registro de herramientas."""

import builtins
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agent.tools.registry import create_tool_registry
from app.exceptions import InvalidPDFException


def test_unknown_tool_returns_error_message():
    registry = create_tool_registry()
    result = registry.execute("nonexistent_tool", {})
    assert "Herramienta 'nonexistent_tool' no encontrada" in result


def test_get_datetime_accepts_none_timezone():
    registry = create_tool_registry()
    result = registry.execute("get_datetime", {"timezone": None})
    data = json.loads(result)
    assert data["timezone"] == "UTC"


def test_get_datetime_uses_requested_timezone():
    registry = create_tool_registry()
    result = registry.execute("get_datetime", {"timezone": "Europe/Madrid"})
    data = json.loads(result)
    assert data["timezone"] == "Europe/Madrid"
    assert "datetime" in data
    assert data["datetime"].endswith("+01:00") or data["datetime"].endswith("+02:00")


def test_get_datetime_rejects_invalid_timezone():
    registry = create_tool_registry()
    result = registry.execute("get_datetime", {"timezone": "Not/AZone"})
    assert "Zona horaria inválida" in result


def test_calculator_rejects_unsupported_operator():
    registry = create_tool_registry()
    result = registry.execute("calculator", {"expression": "1<<1"})
    assert "Error" in result
    assert "Operador no permitido" in result


def test_read_file_truncates_long_content(tmp_path, monkeypatch):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    data = "A" * 9000
    file_path = tmp_path / "README.txt"
    file_path.write_text(data, encoding="utf-8")

    registry = create_tool_registry()
    result = registry.execute("read_file", {"path": "README.txt"})
    assert "... (contenido truncado)" in result


def test_read_file_io_error(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    file_path = tmp_path / "README.txt"
    file_path.write_text("hola", encoding="utf-8")

    original_read_text = Path.read_text

    def fake_read_text(self, *args, **kwargs):
        if self == file_path:
            raise OSError("permiso denegado")
        return original_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fake_read_text)
    registry = create_tool_registry()
    result = registry.execute("read_file", {"path": "README.txt"})
    assert "Error leyendo archivo" in result


def test_write_file_io_error(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    registry = create_tool_registry()

    original_write_text = Path.write_text

    def fake_write_text(self, *args, **kwargs):
        raise OSError("no se puede escribir")

    monkeypatch.setattr(Path, "write_text", fake_write_text)

    result = registry.execute("write_file", {"path": "test.txt", "content": "hola"})
    assert "Error" in result
    assert "Error escribiendo archivo" in result


def test_list_directory_truncates_results(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    workspace_dir = tmp_path
    for index in range(105):
        (workspace_dir / f"file_{index:03d}.txt").write_text("ok", encoding="utf-8")

    registry = create_tool_registry()
    result = registry.execute("list_directory", {"path": "."})
    assert "... y" in result
    assert "entradas más" in result


def test_list_directory_file_path_error(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    file_path = tmp_path / "sample.txt"
    file_path.write_text("hola", encoding="utf-8")

    registry = create_tool_registry()
    result = registry.execute("list_directory", {"path": "sample.txt"})
    assert "no es un directorio" in result


def test_list_directory_os_error(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    workspace_dir = tmp_path / "target"
    workspace_dir.mkdir()

    original_iterdir = Path.iterdir

    def fake_iterdir(self):
        if self == workspace_dir:
            raise OSError("error de disco")
        return original_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", fake_iterdir)

    registry = create_tool_registry()
    result = registry.execute("list_directory", {"path": "target"})
    assert "Error listando directorio" in result


def test_read_pdf_invalid_pdf_exception(monkeypatch, tmp_path):
    monkeypatch.setattr("app.agent.tools.registry.settings.workspace_dir", str(tmp_path))
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    target = pdf_dir / "corrupt.pdf"
    target.write_bytes(b"%PDF-1.4\n%%EOF")

    def fake_extract_pdf_text(path, *args, **kwargs):
        raise RuntimeError("error interno")

    monkeypatch.setattr("app.agent.tools.registry.extract_pdf_text", fake_extract_pdf_text)
    registry = create_tool_registry()
    result = registry.execute("read_pdf", {"filename": "corrupt.pdf"})
    assert "Error en herramienta" in result
    assert "Error procesando PDF" in result


def test_web_search_no_results(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5):
            return []

    monkeypatch.setattr("ddgs.DDGS", FakeDDGS)
    registry = create_tool_registry()
    result = registry.execute("web_search", {"query": "sin resultados"})
    assert "No se encontraron resultados" in result


def test_web_search_import_error(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "ddgs":
            raise ImportError("simulado")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    registry = create_tool_registry()
    result = registry.execute("web_search", {"query": "hola"})
    assert "Librería 'ddgs' no disponible" in result
