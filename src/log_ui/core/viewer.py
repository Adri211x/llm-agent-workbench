"""Reusable FastAPI log-monitor app factory."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles


class ReadableLogHub(Protocol):
    @property
    def log_file(self) -> Path: ...

    def read_from_file(self, limit: int = 200) -> list[dict]: ...


ClearLogsCallback = Callable[[], tuple[int, int]]
BoolCallback = Callable[[], bool]
PathProvider = Callable[[], Path]


def create_log_viewer_app(
    *,
    log_hub: ReadableLogHub,
    log_ui_dir: PathProvider,
    clear_logs_on_disk: ClearLogsCallback,
    request_main_clear_logs: BoolCallback | None = None,
    title: str = "Log Monitor",
    version: str = "1.0.0",
) -> FastAPI:
    app = FastAPI(title=title, version=version)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/logs")
    async def get_logs(limit: int = 200) -> dict:
        entries = log_hub.read_from_file(limit=limit)
        return {
            "count": len(entries),
            "log_file": str(log_hub.log_file),
            "entries": entries,
        }

    @app.post("/api/logs/clear")
    async def clear_logs() -> dict[str, str]:
        main_cleared = request_main_clear_logs() if request_main_clear_logs else True
        cleared, remaining = clear_logs_on_disk()
        if not main_cleared and remaining:
            raise HTTPException(
                status_code=503,
                detail=(
                    "No se pudo contactar con la API principal y quedaron "
                    f"{remaining} fichero(s) con contenido."
                ),
            )
        if remaining:
            return {"message": f"Logs parcialmente limpiados ({remaining} restante(s))."}
        if not main_cleared:
            return {"message": f"Logs limpiados en disco ({cleared} fichero(s))."}
        return {"message": "Logs limpiados"}

    @app.websocket("/ws/logs")
    async def logs_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        last_count = -1
        try:
            while True:
                entries = log_hub.read_from_file(limit=200)
                if len(entries) != last_count:
                    payload = {"type": "logs", "entries": entries}
                    await websocket.send_text(json.dumps(payload, ensure_ascii=False))
                    last_count = len(entries)
                await asyncio.sleep(1)
        except WebSocketDisconnect:
            return

    @app.get("/", response_model=None)
    async def dashboard() -> FileResponse | HTMLResponse:
        index = log_ui_dir() / "index.html"
        if index.exists():
            return FileResponse(index)
        return HTMLResponse("<h1>Log UI no encontrada</h1>", status_code=404)

    static_dir = log_ui_dir()
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    return app
