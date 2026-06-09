"""Project adapter for reusable log-file cleanup helpers."""

from __future__ import annotations

from pathlib import Path

from app.config import settings
from log_ui.core.log_files import _try_remove, _try_truncate
from log_ui.core.log_files import clear_log_files_on_disk as _clear_log_files_on_disk


def clear_log_files_on_disk(
    logs_path: Path | None = None,
    *,
    pattern: str = "system.log*",
    retries: int = 12,
    initial_delay: float = 0.3,
    max_delay: float = 1.5,
) -> tuple[int, int]:
    return _clear_log_files_on_disk(
        logs_path or settings.logs_path,
        pattern=pattern,
        retries=retries,
        initial_delay=initial_delay,
        max_delay=max_delay,
    )


__all__ = ["_try_remove", "_try_truncate", "clear_log_files_on_disk"]
