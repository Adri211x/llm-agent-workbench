"""Tests de limpieza de ficheros de log en disco."""

from pathlib import Path

import log_ui.backend.log_files as log_files
from log_ui.backend.log_files import clear_log_files_on_disk


def test_clear_log_files_on_disk_removes_rotations(tmp_path):
    (tmp_path / "system.log").write_text("a", encoding="utf-8")
    (tmp_path / "system.log.1").write_text("b", encoding="utf-8")
    (tmp_path / "other.txt").write_text("x", encoding="utf-8")

    cleared, remaining = clear_log_files_on_disk(tmp_path, retries=1, initial_delay=0, max_delay=0)

    assert cleared == 2
    assert remaining == 0
    assert (tmp_path / "other.txt").exists()
    assert list(tmp_path.glob("system.log*")) == []


def test_clear_log_files_truncates_when_unlink_fails(monkeypatch, tmp_path):
    (tmp_path / "system.log").write_text("a" * 100, encoding="utf-8")

    def blocking(self, *args, **kwargs):
        raise OSError("locked")

    monkeypatch.setattr(Path, "unlink", blocking)
    monkeypatch.setattr(Path, "rename", blocking)

    cleared, remaining = clear_log_files_on_disk(tmp_path, retries=1, initial_delay=0, max_delay=0)

    assert cleared == 1
    assert remaining == 0
    assert (tmp_path / "system.log").stat().st_size == 0


def test_try_remove_uses_rename_fallback_when_unlink_fails(monkeypatch, tmp_path):
    target = tmp_path / "system.log"
    target.write_text("a", encoding="utf-8")

    calls = {"unlink": 0}
    real_unlink = Path.unlink

    def unlink_first_call_fails(self, *args, **kwargs):
        calls["unlink"] += 1
        if calls["unlink"] == 1:
            raise OSError("locked")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink_first_call_fails)

    assert log_files._try_remove(target) is True
    assert not target.exists()
