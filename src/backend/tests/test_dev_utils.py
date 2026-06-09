"""Tests de utilidades de desarrollo (puertos y logs)."""

from __future__ import annotations

import inspect
import socket
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import dev_utils  # noqa: E402
from dev_utils import (  # noqa: E402
    _LISTEN_STATES,
    all_ports_free,
    clear_logs,
    is_port_free,
    pids_on_port,
)


def test_listen_states_include_spanish_and_english():
    assert "LISTENING" in _LISTEN_STATES
    assert "ESCUCHA" in _LISTEN_STATES


def test_is_port_free_detects_free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert is_port_free(port) is True


def test_is_port_free_detects_occupied_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    port = sock.getsockname()[1]
    try:
        assert is_port_free(port) is False
    finally:
        sock.close()


def test_all_ports_free_with_one_occupied():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    occupied = sock.getsockname()[1]
    try:
        assert all_ports_free((occupied,)) is False
    finally:
        sock.close()


def test_pids_on_port_parses_netstat_line(monkeypatch):
    class FakeResult:
        stdout = (
            "  TCP    0.0.0.0:8000           0.0.0.0:0              ESCUCHA       12345\n"
            "  TCP    127.0.0.1:8000         127.0.0.1:9999         ESTABLISHED     99999\n"
        )

    monkeypatch.setattr(dev_utils.subprocess, "run", lambda *a, **k: FakeResult())
    assert pids_on_port(8000) == {12345}


def test_pids_on_port_ignores_substring_collisions(monkeypatch):
    class FakeResult:
        stdout = (
            "  TCP    0.0.0.0:80000          0.0.0.0:0              LISTENING     11111\n"
            "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING     22222\n"
        )

    monkeypatch.setattr(dev_utils.subprocess, "run", lambda *a, **k: FakeResult())
    assert pids_on_port(8000) == {22222}


def test_clear_logs_on_missing_dir(tmp_path):
    removed, remaining = clear_logs(tmp_path / "nope")
    assert removed == 0
    assert remaining == 0


def test_clear_logs_delegates_to_log_files(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "system.log").write_text("x", encoding="utf-8")
    monkeypatch.setattr(dev_utils, "kill_uvicorn_processes", lambda: 0)
    cleared, remaining = clear_logs(logs, retries=1, initial_delay=0, max_delay=0)
    assert cleared == 1
    assert remaining == 0


def test_importing_dev_utils_does_not_touch_log_hub():
    """dev_utils NO debe importar logging_hub (evita auto-bloqueo en clear-logs)."""
    source = inspect.getsource(dev_utils)
    assert "from log_ui.backend.logging_hub" not in source
    assert "import log_ui.backend.logging_hub" not in source
