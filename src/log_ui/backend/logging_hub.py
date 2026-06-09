"""Project adapter that wires the reusable LogHub to this app's settings."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from app.config import settings
from log_ui.backend.log_files import clear_log_files_on_disk
from log_ui.core.logging_hub import LogHub as CoreLogHub
from log_ui.core.logging_hub import LogHubConfig
from log_ui.core.logging_hub import LogLevel

LogCategory = Literal["system", "api", "agent", "llm", "tool", "document", "mcp"]
MCP_LOG_CATEGORY: LogCategory = "mcp"


def build_log_hub_config() -> LogHubConfig:
    return LogHubConfig(
        log_dir=settings.logs_path,
        filename="system.log",
        logger_name="llm-agent",
        max_bytes=settings.log_max_bytes,
        backup_count=settings.log_backup_count,
        max_memory_logs=500,
    )


class LogHub(CoreLogHub):
    def __init__(self, *, writer: bool = True, config: LogHubConfig | None = None) -> None:
        super().__init__(config or build_log_hub_config(), writer=writer)


def clear_log_files(logs_path: Path | None = None) -> int:
    cleared, _remaining = clear_log_files_on_disk(logs_path)
    return cleared


log_hub = LogHub()

__all__ = [
    "LogCategory",
    "LogHub",
    "LogHubConfig",
    "LogLevel",
    "MCP_LOG_CATEGORY",
    "build_log_hub_config",
    "clear_log_files",
    "log_hub",
]
