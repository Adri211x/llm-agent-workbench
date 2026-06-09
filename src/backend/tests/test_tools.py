"""Tests unitarios para herramientas y schemas."""

import pytest

from app.agent.tools.registry import create_tool_registry
from app.models.schemas import ChatMessage, ChatRequest, ChatResponse, DocumentInfo, ToolCallInfo


@pytest.fixture
def registry():
    return create_tool_registry()


def test_registry_has_all_tools(registry):
    names = {tool["function"]["name"] for tool in registry.get_definitions()}
    expected = {
        "calculator",
        "get_datetime",
        "read_file",
        "write_file",
        "list_directory",
        "list_pdfs",
        "read_pdf",
        "web_search",
        "search_files",
        "search_pdf_content",
        "directory_tree",
        "read_multiple_files",
        "edit_text_file",
        "workspace_stats",
        "json_processor",
        "csv_analyzer",
        "file_operations",
        "text_processor",
        "http_request",
    }
    assert names == expected


def test_calculator(registry):
    assert registry.execute("calculator", {"expression": "2 + 2"}) == "4"
    assert registry.execute("calculator", {"expression": "sqrt(16)"}) == "4"
    assert registry.execute("calculator", {"expression": "15/100 * 840"}) == "126"


def test_calculator_invalid_expression(registry):
    result = registry.execute("calculator", {"expression": "__import__('os')"})
    assert "Error" in result


def test_get_datetime(registry):
    result = registry.execute("get_datetime", {})
    assert "datetime_utc" in result


def test_list_directory(registry):
    result = registry.execute("list_directory", {"path": "."})
    assert "README.txt" in result or "pdfs" in result or "test.txt" in result


def test_read_file(registry):
    result = registry.execute("read_file", {"path": "README.txt"})
    assert "workspace" in result.lower() or "Bienvenido" in result


def test_write_and_read_file(registry):
    registry.execute("write_file", {"path": "test_tools.txt", "content": "hola test"})
    result = registry.execute("read_file", {"path": "test_tools.txt"})
    assert result == "hola test"


def test_list_pdfs_empty(registry, workspace_tmp, monkeypatch):
    monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(workspace_tmp))
    result = registry.execute("list_pdfs", {})
    assert "No hay PDFs" in result


def test_list_pdfs_with_file(registry, workspace_tmp, minimal_pdf_bytes, monkeypatch):
    from app.services.documents import save_uploaded_pdf

    monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(workspace_tmp))
    save_uploaded_pdf("informe.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    result = registry.execute("list_pdfs", {})
    assert "informe.pdf" in result


def test_read_pdf_missing_file(registry):
    result = registry.execute("read_pdf", {"filename": "no-existe.pdf"})
    assert "Error" in result


def test_read_pdf_with_pdfs_prefix(registry, workspace_tmp, minimal_pdf_bytes, monkeypatch):
    from app.services.documents import save_uploaded_pdf

    monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(workspace_tmp))
    saved = save_uploaded_pdf("informe.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    result = registry.execute("read_pdf", {"filename": f"pdfs/{saved['filename']}"})
    assert "Ruta inválida" not in result
    assert "fuera del workspace" not in result


def test_unknown_tool(registry):
    result = registry.execute("herramienta_inventada", {})
    assert "no encontrada" in result


def test_path_traversal_blocked(registry):
    result = registry.execute("read_file", {"path": "../../etc/passwd"})
    assert "Error" in result


def test_chat_request_schema():
    req = ChatRequest(message="hola", history=[ChatMessage(role="user", content="prev")])
    assert req.message == "hola"
    assert len(req.history) == 1


def test_chat_response_schema():
    response = ChatResponse(
        reply="ok",
        tool_calls=[ToolCallInfo(name="calculator", arguments={"expression": "1+1"}, result="2")],
        iterations=1,
    )
    assert response.reply == "ok"
    assert response.tool_calls[0].result == "2"


def test_document_info_schema():
    doc = DocumentInfo(filename="a.pdf", path="pdfs/a.pdf", size_bytes=100, pages=3)
    assert doc.filename == "a.pdf"

