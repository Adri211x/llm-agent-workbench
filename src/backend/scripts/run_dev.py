#!/usr/bin/env python3
"""Arranca API, monitor de logs y panel de métricas en una sola consola."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BACKEND_DIR.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

from app.config import settings  # noqa: E402
from dev_utils import (  # noqa: E402
    is_port_free,
    kill_ports,
    kill_uvicorn_processes,
)

API_HOST = settings.api_host
API_PORT = settings.api_port
LOG_PORT = settings.log_port
METRICS_PORT = settings.metrics_port
METRICS_DIR = BACKEND_DIR.parent / "metrics"
HEALTH_TIMEOUT = 20.0
GRACEFUL_SHUTDOWN_TIMEOUT = 4.0
LOCALHOST_FALLBACK = "127.0.0.1"

DevProcess = subprocess.Popen[Any]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _start_uvicorn(port: int, app: str, *, quiet: bool) -> DevProcess:
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        app,
        "--host",
        API_HOST,
        "--port",
        str(port),
        "--no-server-header",
    ]
    kwargs: dict = {
        "cwd": BACKEND_DIR,
        "env": {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(BACKEND_DIR), str(SRC_DIR), os.environ.get("PYTHONPATH", "")]),
        },
        "stdout": subprocess.DEVNULL if quiet else None,
        "stderr": subprocess.DEVNULL if quiet else None,
        "text": False,
    }
    if sys.platform == "win32":
        # Necesario para enviar CTRL_BREAK_EVENT y permitir cierre limpio del handler de log.
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(cmd, **kwargs)


def _start_metrics(port: int) -> DevProcess:
    """Arranca el dashboard Flask de métricas en segundo plano."""
    env = {
        **os.environ,
        "METRICS_PORT": str(port),
        "METRICS_HOST": LOCALHOST_FALLBACK,
    }
    cmd = [sys.executable, "app.py"]
    kwargs: dict = {
        "cwd": METRICS_DIR,
        "env": env,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "text": False,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen(cmd, **kwargs)


def _wait_http_ok(url: str, timeout: float = HEALTH_TIMEOUT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError, TimeoutError):
            pass
        time.sleep(0.4)
    return False


def _wait_api_ready(port: int, timeout: float = HEALTH_TIMEOUT) -> bool:
    """Espera a que /api/health responda 200."""
    return _wait_http_ok(f"http://127.0.0.1:{port}/api/health", timeout=timeout)


def _open_browser(api_port: int, log_port: int, metrics_port: int) -> None:
    if not _wait_api_ready(api_port):
        return
    webbrowser.open(f"http://localhost:{api_port}")
    webbrowser.open(f"http://localhost:{log_port}")
    if _wait_http_ok(f"http://127.0.0.1:{metrics_port}/health", timeout=HEALTH_TIMEOUT):
        webbrowser.open(f"http://localhost:{metrics_port}")


def _wait_for_any_key() -> None:
    print("\nPulsa cualquier tecla para detener, borrar logs y cerrar.\n")
    if sys.platform == "win32":
        import msvcrt
        msvcrt.getch()
        return
    try:
        input()
    except EOFError:
        pass


# ---------------------------------------------------------------------------
# Shutdown limpio
# ---------------------------------------------------------------------------


def _send_graceful_signal(proc: DevProcess) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            proc.send_signal(signal.CTRL_BREAK_EVENT)
            return
        except (OSError, ValueError):
            pass
    proc.terminate()


def _force_kill(proc: DevProcess) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
            timeout=6,
        )
        return
    proc.kill()


def _try_clear_via_api(port: int) -> None:
    """Cierra el handler de log en la API antes de matar procesos."""
    url = f"http://127.0.0.1:{port}/api/logs/clear"
    request = urllib.request.Request(url, method="POST")
    try:
        urllib.request.urlopen(request, timeout=3)
    except (urllib.error.URLError, OSError, TimeoutError):
        pass


def _shutdown_processes(
    procs: list[DevProcess],
    timeout: float = GRACEFUL_SHUTDOWN_TIMEOUT,
) -> None:
    """1) CTRL_BREAK para que uvicorn cierre handlers. 2) Espera. 3) kill /T si sigue vivo."""
    for proc in procs:
        _send_graceful_signal(proc)

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(p.poll() is not None for p in procs):
            return
        time.sleep(0.15)

    for proc in procs:
        _force_kill(proc)


def _delete_logs_via_subprocess() -> None:
    """Llama a `dev_utils clear-logs` en subproceso aparte: ningún handler abierto aquí."""
    result = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "dev_utils.py"), "clear-logs"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    output = (result.stdout or "").strip()
    if output:
        print(output)
    if result.returncode != 0:
        err = (result.stderr or "").strip()
        if err:
            print(err)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _ports_free_on(host: str) -> bool:
    return all(is_port_free(p, host=host) for p in (API_PORT, LOG_PORT, METRICS_PORT))


def _resolve_host() -> str | None:
    """Devuelve un host con los puertos libres, con fallback a 127.0.0.1 si 0.0.0.0 está bloqueado.

    Causa común: PIDs fantasma de Windows o reservas de Hyper-V/WSL sobre 0.0.0.0
    que no aparecen como procesos vivos pero impiden el bind.
    """
    if _ports_free_on(API_HOST):
        return API_HOST

    print(f"Liberando puertos {API_PORT}, {LOG_PORT} y {METRICS_PORT} en {API_HOST}...")
    kill_ports((API_PORT, LOG_PORT, METRICS_PORT))
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        if _ports_free_on(API_HOST):
            return API_HOST
        time.sleep(0.25)

    kill_uvicorn_processes()
    time.sleep(0.5)
    if _ports_free_on(API_HOST):
        return API_HOST

    if API_HOST != LOCALHOST_FALLBACK and _ports_free_on(LOCALHOST_FALLBACK):
        print(
            f"AVISO: {API_HOST} sigue bloqueado (probable socket fantasma de Windows). "
            f"Arrancando en {LOCALHOST_FALLBACK} para esta sesión."
        )
        print(f"       Para fijarlo, pon API_HOST={LOCALHOST_FALLBACK} en src\\backend\\.env.")
        return LOCALHOST_FALLBACK

    return None


def main() -> int:
    global API_HOST
    resolved = _resolve_host()
    if resolved is None:
        ocupados = [p for p in (API_PORT, LOG_PORT, METRICS_PORT) if not is_port_free(p, host=API_HOST)]
        print(f"ERROR: los puertos {ocupados} siguen ocupados en {API_HOST}.")
        print("Cierra los python.exe del Administrador de tareas y vuelve a lanzar start.bat.")
        return 1
    API_HOST = resolved

    if not METRICS_DIR.is_dir():
        print(f"ERROR: no se encontró la carpeta de métricas en {METRICS_DIR}")
        return 1

    _delete_logs_via_subprocess()

    log_viewer = _start_uvicorn(LOG_PORT, "log_ui.backend.log_viewer:app", quiet=True)
    api = _start_uvicorn(API_PORT, "app.main:app", quiet=False)
    metrics = _start_metrics(METRICS_PORT)
    procs = [api, log_viewer, metrics]

    try:
        if not _wait_api_ready(API_PORT, timeout=HEALTH_TIMEOUT):
            print(f"\nERROR: la API no respondió en {HEALTH_TIMEOUT:.0f}s.")
            return 1

        metrics_ok = _wait_http_ok(
            f"http://127.0.0.1:{METRICS_PORT}/health",
            timeout=HEALTH_TIMEOUT,
        )
        if not metrics_ok:
            print(f"\nAVISO: el panel de métricas no respondió en {HEALTH_TIMEOUT:.0f}s.")
            print(f"       Comprueba dependencias: pip install -r ..\\metrics\\requirements.txt")

        print(f"\nAPI:      http://localhost:{API_PORT}")
        print(f"Logs:     http://localhost:{LOG_PORT}")
        print(f"Métricas: http://localhost:{METRICS_PORT}")

        threading.Thread(
            target=_open_browser,
            args=(API_PORT, LOG_PORT, METRICS_PORT),
            daemon=True,
        ).start()

        try:
            _wait_for_any_key()
        except KeyboardInterrupt:
            pass
    finally:
        print("\nCerrando servicios...")
        _try_clear_via_api(API_PORT)
        _shutdown_processes(procs)
        # Doble salvaguarda: matar cualquier huérfano y esperar a que el puerto sea bindeable.
        kill_uvicorn_processes()
        kill_ports((API_PORT, LOG_PORT, METRICS_PORT))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and not _ports_free_on(API_HOST):
            time.sleep(0.25)
        _delete_logs_via_subprocess()
        print("Hecho.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
