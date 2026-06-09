#!/usr/bin/env python3
"""Utilidades de arranque/parada para desarrollo (Windows-friendly).

Diseño:
- Detección de puertos ocupados vía `socket.bind()` real (no `netstat`):
  es el único modo fiable de saber si el puerto está disponible para `bind()`,
  porque netstat marca un puerto como no-LISTENING aún si Windows lo mantiene
  en TIME_WAIT y `bind()` sigue fallando con WinError 10048.
- Borrado de logs SIN importar `log_ui.backend.logging_hub`: importarlo instanciaría
  `LogHub` y abriría un `RotatingFileHandler` sobre `system.log`, bloqueando
  el propio fichero que queremos eliminar.
"""

from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(SRC_DIR))

# Solo importamos `settings` (config liviana, sin handlers de logging).
from app.config import settings  # noqa: E402
from log_ui.backend.log_files import clear_log_files_on_disk  # noqa: E402

DEFAULT_PORTS: tuple[int, ...] = (8000, 8001, 8002)
_LISTEN_STATES = {"LISTENING", "ESCUCHA"}
_NETSTAT_TIMEOUT = 8.0
_TASKKILL_TIMEOUT = 6.0


# ---------------------------------------------------------------------------
# Detección de puertos
# ---------------------------------------------------------------------------


def is_port_free(port: int, host: str = "0.0.0.0") -> bool:
    """True si el puerto se puede bindear ahora mismo (test real, ignora TIME_WAIT)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # SO_EXCLUSIVEADDRUSE en Windows evita falsos positivos por SO_REUSEADDR.
    if sys.platform == "win32":
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        except (AttributeError, OSError):
            pass
    try:
        sock.bind((host, port))
    except OSError:
        return False
    finally:
        sock.close()
    return True


def all_ports_free(ports: tuple[int, ...] = DEFAULT_PORTS) -> bool:
    return all(is_port_free(p) for p in ports)


def pids_on_port(port: int) -> set[int]:
    """PIDs en escucha en un puerto vía netstat (EN/ES)."""
    try:
        result = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=_NETSTAT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()

    pids: set[int] = set()
    needle = f":{port} "
    for line in result.stdout.splitlines():
        if needle not in line:
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        if parts[3].upper() not in _LISTEN_STATES:
            continue
        try:
            pid = int(parts[-1])
        except ValueError:
            continue
        if pid > 0:
            pids.add(pid)
    return pids


def pid_is_alive(pid: int) -> bool:
    if pid <= 0 or sys.platform != "win32":
        return False
    result = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=_TASKKILL_TIMEOUT,
    )
    return str(pid) in result.stdout


# ---------------------------------------------------------------------------
# Matanza de procesos
# ---------------------------------------------------------------------------


def _taskkill(pid: int) -> bool:
    """`taskkill /F /T /PID` con timeout. True si el proceso ya no existe después."""
    if sys.platform != "win32":
        return False
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        capture_output=True,
        check=False,
        timeout=_TASKKILL_TIMEOUT,
    )
    return not pid_is_alive(pid)


def kill_uvicorn_processes() -> int:
    """Termina procesos python.exe cuya línea de comandos contiene 'uvicorn'."""
    if sys.platform != "win32":
        return 0
    ps_script = (
        "$ids = Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -and $_.CommandLine -match 'uvicorn' } | "
        "Select-Object -ExpandProperty ProcessId; "
        "foreach ($id in $ids) { "
        "  Stop-Process -Id $id -Force -ErrorAction SilentlyContinue; "
        "  Write-Output $id "
        "}"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return sum(1 for line in result.stdout.splitlines() if line.strip().isdigit())


def kill_ports(
    ports: tuple[int, ...] = DEFAULT_PORTS,
    *,
    max_attempts: int = 6,
    wait_each: float = 0.5,
) -> int:
    """Libera puertos. Reintenta hasta `is_port_free()` real (no solo no-LISTENING)."""
    killed = 0
    for attempt in range(max_attempts):
        pending = [p for p in ports if not is_port_free(p)]
        if not pending:
            return killed

        for port in pending:
            for pid in pids_on_port(port):
                if _taskkill(pid):
                    killed += 1

        # Como red de seguridad para uvicorns hijos sin entrada netstat.
        if attempt == 1:
            killed += kill_uvicorn_processes()

        time.sleep(wait_each)
    return killed


def wait_ports_free(
    ports: tuple[int, ...] = DEFAULT_PORTS,
    timeout: float = 15.0,
) -> bool:
    """True cuando los puertos pueden bindearse (no solo "no LISTENING")."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all_ports_free(ports):
            return True
        time.sleep(0.25)
    return all_ports_free(ports)


# ---------------------------------------------------------------------------
# Borrado de logs (usa log_ui.backend.log_files; no importa LogHub para evitar auto-bloqueo)
# ---------------------------------------------------------------------------


def logs_dir() -> Path:
    return settings.logs_path


def clear_logs(
    path: Path | None = None,
    *,
    retries: int = 12,
    initial_delay: float = 0.3,
    max_delay: float = 1.5,
) -> tuple[int, int]:
    """Mata uvicorns huérfanos y limpia system.log* en disco."""
    kill_uvicorn_processes()
    return clear_log_files_on_disk(
        path or logs_dir(),
        retries=retries,
        initial_delay=initial_delay,
        max_delay=max_delay,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _action_kill_ports() -> int:
    killed = kill_ports()
    free = wait_ports_free(timeout=10)
    suffix = "" if free else " (algún puerto sigue ocupado)"
    print(f"Puertos liberados: {killed} proceso(s) eliminado(s){suffix}.")
    return 0 if free else 1


def _action_clear_logs() -> int:
    kill_uvicorn_processes()
    cleared, remaining = clear_logs()
    if remaining:
        print(
            f"AVISO: {remaining} fichero(s) de log mantienen contenido "
            "(probable lock de SearchIndexer/antivirus). Reintenta en unos segundos."
        )
        return 1
    print(f"Logs limpiados: {cleared} fichero(s).")
    return 0


def _action_kill_and_clear() -> int:
    kill_ports()
    wait_ports_free(timeout=10)
    cleared, remaining = clear_logs()
    msg = f"Puertos liberados; logs limpiados: {cleared}"
    if remaining:
        msg += f" (quedaron {remaining} con contenido)"
    print(msg + ".")
    return 0 if remaining == 0 else 1


_ACTIONS = {
    "kill-ports": _action_kill_ports,
    "clear-logs": _action_clear_logs,
    "kill-and-clear": _action_kill_and_clear,
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Utilidades dev (puertos y logs)")
    parser.add_argument("action", choices=sorted(_ACTIONS))
    args = parser.parse_args()
    return _ACTIONS[args.action]()


if __name__ == "__main__":
    raise SystemExit(main())
