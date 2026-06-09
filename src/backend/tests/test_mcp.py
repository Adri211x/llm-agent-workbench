"""Tests para el servidor MCP."""

from unittest.mock import MagicMock, patch

import pytest

from app.agent.tools.registry import create_tool_registry
from app.mcp.server import MCPServer, execute_mcp_tool, get_mcp_tools_list
from mcp.types import CallToolRequest


@pytest.fixture(autouse=True)
def reset_mcp_singleton():
    import app.mcp.server as mcp_module

    mcp_module.mcp_server = None
    yield
    mcp_module.mcp_server = None


def test_get_mcp_tools_list_matches_registry():
    registry_tools = {t["function"]["name"] for t in create_tool_registry().get_definitions()}
    mcp_tools = {t["function"]["name"] for t in get_mcp_tools_list()}
    assert mcp_tools == registry_tools
    assert len(mcp_tools) == 19


def test_execute_mcp_tool_calculator():
    assert execute_mcp_tool("calculator", {"expression": "3 + 4"}) == "7"


def test_execute_mcp_tool_unknown():
    result = execute_mcp_tool("herramienta_inexistente", {})
    assert "no encontrada" in result


def test_mcp_server_registry_has_handlers():
    server = MCPServer()
    assert len(server.registry.get_definitions()) == 19
    assert CallToolRequest in server.server.request_handlers


def test_run_stdio_respects_disabled_flag(monkeypatch):
    monkeypatch.setattr("app.mcp.server.settings.mcp_enabled", False)
    server = MCPServer()

    async def run():
        await server.run_stdio()

    import asyncio

    asyncio.run(run())


def test_workspace_tools_via_mcp_registry(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.workspace_dir", str(tmp_path))
    monkeypatch.setattr("app.agent.tools.new_tools.settings.workspace_dir", str(tmp_path))
    (tmp_path / "a.txt").write_text("hola", encoding="utf-8")
    (tmp_path / "b.txt").write_text("mundo", encoding="utf-8")

    tree = execute_mcp_tool("directory_tree", {"path": ".", "max_depth": 1})
    assert "a.txt" in tree

    combined = execute_mcp_tool("read_multiple_files", {"paths": ["a.txt", "b.txt"]})
    assert "hola" in combined and "mundo" in combined


def test_http_request_via_mcp_mocked():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"Content-Type": "application/json"}
    mock_response.text = '{"ok": true}'

    with patch("app.agent.tools.new_tools.requests.get", return_value=mock_response):
        raw = execute_mcp_tool("http_request", {"method": "GET", "url": "https://example.com/api"})
    assert '"status_code": 200' in raw
