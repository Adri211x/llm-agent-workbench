"""Operaciones sobre ficheros de log en disco (sin instanciar LogHub ni abrir handlers)."""

from __future__ import annotations

import sys
import time
from pathlib import Path


def _try_remove(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        pass

    if sys.platform == "win32":
        renamed = path.with_suffix(path.suffix + f".del-{int(time.time() * 1000)}")
        try:
            path.rename(renamed)
        except OSError:
            return False
        try:
            renamed.unlink()
            return True
        except OSError:
            return False
    return False


def _try_truncate(path: Path) -> bool:
    """Vacía el fichero; suele funcionar aunque otro proceso tenga un lock de lectura."""
    try:
        with open(path, "wb"):
            pass
        return path.stat().st_size == 0
    except OSError:
        return False


def clear_log_files_on_disk(
    logs_path: Path,
    *,
    pattern: str = "system.log*",
    retries: int = 12,
    initial_delay: float = 0.3,
    max_delay: float = 1.5,
) -> tuple[int, int]:
    """Borra o vacia logs que coincidan con `pattern`. Retorna (procesados, restantes_con_contenido)."""
    target = logs_path
    if not target.exists():
        return (0, 0)

    cleared = 0
    delay = initial_delay
    for attempt in range(retries):
        pending = list(target.glob(pattern))
        if not pending:
            return (cleared, 0)

        for log_file in pending:
            if _try_remove(log_file):
                cleared += 1
                continue
            if _try_truncate(log_file):
                cleared += 1

        leftover = [f for f in target.glob(pattern) if f.exists() and f.stat().st_size > 0]
        if not leftover:
            return (cleared, 0)

        if attempt < retries - 1:
            time.sleep(delay)
            delay = min(delay * 1.4, max_delay)

    return (
        cleared,
        sum(1 for f in target.glob(pattern) if f.exists() and f.stat().st_size > 0),
    )
