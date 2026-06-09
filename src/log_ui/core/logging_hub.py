"""Reusable JSONL logging hub with rotation and an in-memory buffer."""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Literal

from .log_files import clear_log_files_on_disk

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
LogCategory = str


@dataclass(frozen=True)
class LogHubConfig:
    log_dir: Path
    filename: str = "system.log"
    logger_name: str = "app-logs"
    max_bytes: int = 10_485_760
    backup_count: int = 5
    max_memory_logs: int = 500

    @property
    def log_file(self) -> Path:
        return self.log_dir / self.filename

    @property
    def rotation_pattern(self) -> str:
        return f"{self.filename}*"


class LogHub:
    def __init__(self, config: LogHubConfig, *, writer: bool = True) -> None:
        self.config = config
        self._writer = writer
        self._lock = threading.Lock()
        self._entries: deque[dict[str, Any]] = deque(maxlen=config.max_memory_logs)
        self._log_file = config.log_file
        self._log_file.parent.mkdir(parents=True, exist_ok=True)

        self._logger = logging.getLogger(config.logger_name)
        self._handler: RotatingFileHandler | None = None
        if writer:
            self._open_handler()

    def _open_handler(self) -> None:
        self._handler = RotatingFileHandler(
            str(self._log_file),
            maxBytes=self.config.max_bytes,
            backupCount=self.config.backup_count,
            encoding="utf-8",
        )
        self._logger.addHandler(self._handler)
        self._logger.setLevel(logging.DEBUG)

    def log(
        self,
        message: str,
        *,
        level: LogLevel = "INFO",
        category: LogCategory = "system",
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "category": category,
            "message": message,
            "details": details or {},
        }

        if not self._writer or self._handler is None:
            return entry

        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self._entries.append(entry)
            self._logger.log(getattr(logging, level, logging.INFO), line)
        return entry

    def get_recent(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._entries)
        return items[-limit:]

    def read_from_file(self, limit: int = 200) -> list[dict[str, Any]]:
        if not self._log_file.exists():
            return []
        try:
            lines = self._log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            return []

        entries: list[dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                if "{" in line:
                    json_part = line[line.index("{") :]
                    entries.append(json.loads(json_part))
            except (json.JSONDecodeError, ValueError):
                continue
        return entries

    def clear(self) -> tuple[int, int]:
        with self._lock:
            self._entries.clear()
            if self._handler is not None:
                self._handler.close()
                self._logger.removeHandler(self._handler)
                self._handler = None

            cleared, remaining = clear_log_files_on_disk(
                self._log_file.parent,
                pattern=self.config.rotation_pattern,
            )

            if self._writer:
                self._open_handler()

            return cleared, remaining

    @property
    def log_file(self) -> Path:
        return self._log_file
