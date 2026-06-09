import json
import hmac
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, Header, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.requests import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.extension import StrOrCallableStr
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.agent.loop import AgentLoop, normalize_user_message
from app.agent.tools.registry import create_tool_registry
from app.config import settings
from app.exceptions import LLMException
from app.llm.client import LLMClient
from log_ui.backend.log_files import clear_log_files_on_disk
from log_ui.backend.logging_hub import log_hub
from app.metrics_bridge import record_security
from app.middleware.request_logging import RequestLoggingMiddleware
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    DocumentInfo,
    HealthResponse,
    ToolInfo,
    UploadResponse,
)
from app.services.documents import (
    clear_all_pdfs,
    delete_pdf,
    list_pdf_documents,
    pdfs_dir,
    save_uploaded_pdf,
)
from app.mcp import get_mcp_tools_list, execute_mcp_tool

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
FRONTEND_LOG_FILE = settings.frontend_logs_path / "frontend.log"

# Incrementar al cambiar lógica del agente; visible en /api/health
AGENT_VERSION = "4"


class NoCacheStaticFiles(StaticFiles):
    # Evita caché de archivos estáticos para asegurar siempre versión actualizada
    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "no-cache"
        return response


app = FastAPI(
    title="LLM Agent API",
    description="API local con agente y herramientas con autenticación",
    version="1.0.0",
)

# Middleware
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# Rate limiting (desactivable vía RATE_LIMIT_ENABLED=false)
rate_limit_defaults = cast(
    "list[StrOrCallableStr]",
    [f"{settings.rate_limit_requests}/{settings.rate_limit_period} seconds"],
)
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=rate_limit_defaults,
    enabled=settings.rate_limit_enabled,
)
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)

async def rate_limit_exceeded_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": "Rate limit exceeded."},
    )

app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

tool_registry = create_tool_registry()
llm_client = LLMClient()
agent_loop = AgentLoop(llm=llm_client, tools=tool_registry)

_health_cache: tuple[float, bool] | None = None
_last_logged_health: bool | None = None
HEALTH_CACHE_TTL = 30
server_boot_id: str = uuid.uuid4().hex


def _write_frontend_log(payload: dict) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": str(payload.get("level") or "INFO").upper()[:20],
        "category": "frontend",
        "message": str(payload.get("message") or "Evento frontend")[:1000],
        "details": payload.get("details") if isinstance(payload.get("details"), dict) else {},
    }
    FRONTEND_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    with FRONTEND_LOG_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _verify_api_key(x_api_key: str | None = Header(None)) -> None:
    """Verifica que la API key sea válida."""
    if not settings.api_key:
        return  # Sin autenticación en desarrollo
    
    if not x_api_key:
        record_security("missing_api_key")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key requerida",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not hmac.compare_digest(x_api_key, settings.api_key):
        log_hub.log(
            "Intento de acceso con API key inválida",
            category="api",
            level="WARNING",
            details={"source": "auth_check"},
        )
        record_security("invalid_api_key")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API key inválida",
        )


@app.on_event("startup")
# Se ejecuta al iniciar la API: limpia PDFs y registra el evento de inicio
async def startup() -> None:
    global server_boot_id
    server_boot_id = uuid.uuid4().hex
    pdfs_dir()
    logs_cleared, logs_remaining = log_hub.clear()
    front_logs_cleared, front_logs_remaining = clear_log_files_on_disk(
        settings.frontend_logs_path,
        pattern="frontend.log*",
    )
    removed = clear_all_pdfs()
    log_hub.log(
        "API principal iniciada",
        category="system",
        details={
            "port": settings.api_port,
            "model": settings.llm_model,
            "pdfs_cleared": removed,
            "logs_cleared": logs_cleared,
            "logs_remaining": logs_remaining,
            "front_logs_cleared": front_logs_cleared,
            "front_logs_remaining": front_logs_remaining,
            "agent_version": AGENT_VERSION,
        },
    )


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    global _health_cache, _last_logged_health
    now = time.monotonic()
    if _health_cache and (now - _health_cache[0]) < HEALTH_CACHE_TTL:
        reachable = _health_cache[1]
    else:
        reachable = await llm_client.is_reachable()
        _health_cache = (now, reachable)
    status = "ok" if reachable else "degraded"
    if _last_logged_health != reachable:
        log_hub.log(
            f"Health check: {status}",
            category="system",
            details={"llm_reachable": reachable},
        )
        _last_logged_health = reachable
    return HealthResponse(
        status=status,
        llm_reachable=reachable,
        llm_model=settings.llm_model,
        tools_count=len(tool_registry.get_definitions()),
        server_boot_id=server_boot_id,
        agent_version=AGENT_VERSION,
    )


@app.post("/api/logs/clear")
async def clear_system_logs(
    _=Depends(_verify_api_key),
) -> dict[str, str]:
    """Limpia logs en disco y reinicia el handler del proceso API."""
    _cleared, back_remaining = log_hub.clear()
    _front_cleared, front_remaining = clear_log_files_on_disk(
        settings.frontend_logs_path,
        pattern="frontend.log*",
    )
    remaining = back_remaining + front_remaining
    if remaining:
        return {
            "message": (
                f"Logs parcialmente limpiados ({remaining} fichero(s) aún con contenido). "
                "Reintenta en unos segundos."
            )
        }
    return {"message": "Logs limpiados"}


@app.post("/api/frontend/logs")
async def capture_frontend_log(request: Request) -> dict[str, str]:
    """Guarda errores/eventos del navegador en logs/front."""
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {"message": str(payload)}
    _write_frontend_log(payload)
    return {"message": "Log guardado"}


@app.get("/api/tools", response_model=list[ToolInfo])
# Devuelve la lista de herramientas disponibles para el agente
async def list_tools() -> list[ToolInfo]:
    return [ToolInfo(**info) for info in tool_registry.get_info()]


@app.get("/api/documents", response_model=list[DocumentInfo])
# Lista todos los PDFs disponibles en el workspace
async def list_documents() -> list[DocumentInfo]:
    return [DocumentInfo.model_validate(doc) for doc in list_pdf_documents()]


@app.post("/api/documents/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    _=Depends(_verify_api_key),
) -> UploadResponse:
    """Carga un documento PDF. Requiere API key en header X-API-Key."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Nombre de archivo requerido.")

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Solo se permiten archivos PDF.")

    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Archivo demasiado grande. Máximo: {settings.max_upload_mb}MB"
        )
    try:
        saved = save_uploaded_pdf(file.filename, data, settings.max_upload_bytes)
    except ValueError as exc:
        log_hub.log(
            f"PDF rechazado: {file.filename}",
            category="document",
            level="WARNING",
            details={"error": str(exc)},
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        log_hub.log(
            f"Error subiendo PDF: {file.filename}",
            category="document",
            level="ERROR",
            details={"error": str(exc)},
        )
        raise HTTPException(status_code=500, detail=f"Error al guardar PDF: {exc}") from exc

    document = DocumentInfo.model_validate(saved)
    log_hub.log(
        f"PDF subido: {document.filename}",
        category="document",
        details={
            "pages": document.pages,
            "size_bytes": document.size_bytes,
            "path": str(settings.workspace_path / document.path),
        },
    )
    return UploadResponse(
        message=(
            f"PDF '{document.filename}' subido correctamente. "
            "El agente ya puede leerlo con read_pdf."
        ),
        document=document,
    )


@app.delete("/api/documents/{filename}")
async def remove_document(
    filename: str,
    _=Depends(_verify_api_key),
) -> dict[str, str]:
    """Elimina un documento PDF. Requiere API key."""
    
    try:
        delete_pdf(filename)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    
    log_hub.log(f"PDF eliminado: {filename}", category="document")
    return {"message": f"PDF '{filename}' eliminado."}


async def run_agent(
    user_message: str,
    history: list | None = None,
    system_prompt: str | None = None,
) -> ChatResponse:
    """Punto único de invocación del agente (test-friendly: se mockea aquí)."""
    return await agent_loop.run(
        user_message=user_message,
        history=history,
        system_prompt=system_prompt,
    )


@app.post("/api/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    _=Depends(_verify_api_key),
) -> ChatResponse:
    """Chat con el agente. Requiere API key en header X-API-Key."""

    message = normalize_user_message(request.message)
    preview = message[:120] + ("..." if len(message) > 120 else "")
    log_hub.log("Nueva petición de chat", category="agent", details={"message_preview": preview})

    try:
        response = await run_agent(
            user_message=message,
            history=request.history,
            system_prompt=request.system_prompt if settings.allow_custom_system_prompt else None,
        )
        log_hub.log(
            "Chat completado",
            category="agent",
            details={
                "iterations": response.iterations,
                "tools_used": len(response.tool_calls),
                "reply_preview": response.reply[:160],
            },
        )
        return response
    except LLMException as exc:
        log_hub.log(
            "Error LLM en chat",
            category="agent",
            level="ERROR",
            details={"error": str(exc)},
        )
        raise HTTPException(status_code=503, detail=f"Error del LLM: {exc}") from exc
    except Exception as exc:
        log_hub.log(
            "Error inesperado en chat",
            category="agent",
            level="ERROR",
            details={"error": str(exc)},
        )
        raise HTTPException(status_code=502, detail=f"Error del agente: {exc}") from exc


NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


@app.get("/")
# Sirve la página HTML principal del frontend
async def serve_index() -> HTMLResponse:
    index = FRONTEND_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=404, detail="Frontend no encontrado")
    return HTMLResponse(index.read_text(encoding="utf-8"), headers=NO_STORE_HEADERS)


if FRONTEND_DIR.exists():
    app.mount("/static", NoCacheStaticFiles(directory=FRONTEND_DIR), name="static")
