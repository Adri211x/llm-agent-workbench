import time
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from log_ui.backend.logging_hub import log_hub
from app.metrics_bridge import record_request


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    # Intercepta y registra todas las peticiones HTTP con tiempo de respuesta
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path.startswith("/static"):
            return await call_next(request)

        started = time.perf_counter()
        try:
            response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            log_hub.log(
                f"{request.method} {request.url.path} → {response.status_code}",
                category="api",
                level="INFO" if response.status_code < 400 else "WARNING",
                details={"duration_ms": elapsed_ms, "client": request.client.host if request.client else None},
            )
            record_request(
                endpoint=request.url.path,
                method=request.method,
                status_code=response.status_code,
                latency_ms=elapsed_ms,
            )
            return response
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            log_hub.log(
                f"{request.method} {request.url.path} → ERROR",
                category="api",
                level="ERROR",
                details={"duration_ms": elapsed_ms, "error": str(exc)},
            )
            record_request(
                endpoint=request.url.path,
                method=request.method,
                status_code=500,
                latency_ms=elapsed_ms,
            )
            raise
