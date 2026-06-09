"""Tests del hub de logs (escritura, rotación y saneamiento)."""

import json

from log_ui.backend.logging_hub import LogHub, clear_log_files


def test_log_writes_entry_and_file(tmp_path, monkeypatch):
    monkeypatch.setattr("log_ui.backend.logging_hub.settings.logs_dir", str(tmp_path / "logs"))
    hub = LogHub()

    entry = hub.log("evento de prueba", category="api", level="INFO", details={"ok": True})

    assert entry["message"] == "evento de prueba"
    assert entry["category"] == "api"
    assert hub.get_recent(10)[-1]["message"] == "evento de prueba"

    file_entries = hub.read_from_file()
    assert len(file_entries) == 1
    assert file_entries[0]["details"]["ok"] is True


def test_log_clear_resets_memory_and_disk(tmp_path, monkeypatch):
    monkeypatch.setattr("log_ui.backend.logging_hub.settings.logs_dir", str(tmp_path / "logs"))
    hub = LogHub()
    hub.log("uno")
    hub.log("dos")
    cleared, remaining = hub.clear()
    assert cleared >= 1
    assert remaining == 0
    assert hub.get_recent() == []
    assert hub.read_from_file() == []


def test_clear_log_files_removes_rotated_backups(tmp_path, monkeypatch):
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    (logs_dir / "system.log").write_text("actual", encoding="utf-8")
    (logs_dir / "system.log.1").write_text("rotado", encoding="utf-8")
    (logs_dir / "system.log.2").write_text("rotado", encoding="utf-8")

    removed = clear_log_files(logs_dir)

    assert removed == 3
    assert list(logs_dir.glob("system.log*")) == []


def test_clear_log_files_on_missing_dir_returns_zero(tmp_path):
    assert clear_log_files(tmp_path / "nope") == 0


def test_read_from_file_skips_invalid_json_lines(tmp_path, monkeypatch):
    monkeypatch.setattr("log_ui.backend.logging_hub.settings.logs_dir", str(tmp_path / "logs"))
    hub = LogHub()
    hub.log_file.write_text(
        "invalid line\n" + json.dumps({"message": "ok"}) + "\n",
        encoding="utf-8",
    )

    entries = hub.read_from_file()
    assert len(entries) == 1
    assert entries[0]["message"] == "ok"


def test_log_file_property_creates_parent_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("log_ui.backend.logging_hub.settings.logs_dir", str(tmp_path / "logs"))
    hub = LogHub()
    assert hub.log_file.exists()
    assert hub.log_file.parent.samefile(tmp_path / "logs")
