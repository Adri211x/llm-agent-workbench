"""
Servidor MCP (Model Context Protocol) para exponer herramientas.

Permite que clientes MCP (como Claude Desktop o Cursor) accedan a las
herramientas del agente vía stdio.
"""

from __future__ import annotations

import asyncio
from typing import Any

import mcp.types as types
from mcp.server import NotificationOptions, Server
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server

from app.agent.tools.registry import create_tool_registry
from app.config import settings
from log_ui.backend.logging_hub import MCP_LOG_CATEGORY, log_hub

mcp_server: "MCPServer | None" = None


class MCPServer:
    """Servidor MCP que expone las herramientas del agente."""

    def __init__(self) -> None:
        self.server = Server("agent-mcp-server")
        self.registry = create_tool_registry()
        self._setup_handlers()

    def _setup_handlers(self) -> None:
        @self.server.list_tools()
        async def list_tools() -> list[types.Tool]:
            tools: list[types.Tool] = []
            for tool_def in self.registry.get_definitions():
                func = tool_def["function"]
                tools.append(
                    types.Tool(
                        name=func["name"],
                        description=func["description"],
                        inputSchema=func["parameters"],
                    )
                )
            return tools

        @self.server.call_tool()
        async def call_tool(
            name: str,
            arguments: dict | None,
        ) -> list[types.TextContent]:
            try:
                result = self.registry.execute(name, arguments or {})
                log_hub.log(
                    f"MCP tool executed: {name}",
                    category=MCP_LOG_CATEGORY,
                    level="INFO",
                    details={"tool": name, "arguments_keys": list((arguments or {}).keys())},
                )
                return [types.TextContent(type="text", text=result)]
            except Exception as exc:
                error_msg = f"Error ejecutando herramienta '{name}': {exc}"
                log_hub.log(error_msg, category=MCP_LOG_CATEGORY, level="ERROR")
                return [types.TextContent(type="text", text=error_msg)]

    async def run_stdio(self) -> None:
        if not settings.mcp_enabled:
            log_hub.log("MCP deshabilitado por configuración", category=MCP_LOG_CATEGORY, level="WARNING")
            return

        async with stdio_server() as (read_stream, write_stream):
            log_hub.log("MCP Server started (stdio mode)", category=MCP_LOG_CATEGORY, level="INFO")
            await self.server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name="agent-mcp-server",
                    server_version="1.0.0",
                    capabilities=self.server.get_capabilities(
                        notification_options=NotificationOptions(),
                        experimental_capabilities={},
                    ),
                ),
            )


def get_mcp_server() -> MCPServer:
    global mcp_server
    if mcp_server is None:
        mcp_server = MCPServer()
    return mcp_server


async def run_mcp_stdio() -> None:
    await get_mcp_server().run_stdio()


def get_mcp_tools_list() -> list[dict[str, Any]]:
    return get_mcp_server().registry.get_definitions()


def execute_mcp_tool(name: str, arguments: dict[str, Any]) -> str:
    return get_mcp_server().registry.execute(name, arguments)


def main() -> None:
    asyncio.run(run_mcp_stdio())


if __name__ == "__main__":
    main()
