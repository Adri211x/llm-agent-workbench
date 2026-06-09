"""Project adapter for the reusable log monitor."""

from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = SRC_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from log_ui.backend.log_files import clear_log_files_on_disk
from log_ui.backend.logging_hub import LogHub
from log_ui.core.viewer import create_log_viewer_app

LOG_UI_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Solo lectura: el proceso API (:8000) es el writer real del fichero.
log_hub = LogHub(writer=False)


def _request_main_clear_logs() -> bool:
    url = f"http://127.0.0.1:{settings.api_port}/api/logs/clear"
    request = urllib.request.Request(url, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _clear_all_log_files_on_disk() -> tuple[int, int]:
    back_cleared, back_remaining = clear_log_files_on_disk(settings.logs_path)
    front_cleared, front_remaining = clear_log_files_on_disk(
        settings.frontend_logs_path,
        pattern="frontend.log*",
    )
    return back_cleared + front_cleared, back_remaining + front_remaining


app = create_log_viewer_app(
    log_hub=log_hub,
    log_ui_dir=lambda: LOG_UI_DIR,
    clear_logs_on_disk=lambda: _clear_all_log_files_on_disk(),
    request_main_clear_logs=lambda: _request_main_clear_logs(),
    title="LLM Agent - Log Monitor",
    version="1.0.0",
)
