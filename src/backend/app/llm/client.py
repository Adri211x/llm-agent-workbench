import asyncio
import json
import re
from typing import Any

from openai import AsyncOpenAI, BadRequestError, APITimeoutError, APIConnectionError

from app.config import settings
from app.exceptions import LLMException, LLMTimeoutException, LLMConnectionException
from log_ui.backend.logging_hub import log_hub


# Normaliza la URL base añadiendo /v1 si no existe
def normalize_base_url(url: str) -> str:
    base = url.rstrip("/")
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return base


# Normaliza llamadas de herramientas del LLM a formato estándar
def normalize_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for call in tool_calls:
        fn = call.get("function", {})
        args = fn.get("arguments", {})
        if args is None:
            args = {}
        if isinstance(args, dict):
            args = json.dumps(args, ensure_ascii=False)
        normalized.append(
            {
                "id": call.get("id") or f"call_{len(normalized)}",
                "type": "function",
                "function": {
                    "name": fn.get("name", ""),
                    "arguments": args,
                },
            }
        )
    return normalized


class LLMClient:
    """Cliente unificado vía API OpenAI-compatible con reintentos y timeouts."""

    # Inicializa el cliente LLM con configuración de reintentos y timeouts
    def __init__(self) -> None:
        self.base_url = normalize_base_url(settings.llm_base_url)
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout
        self.max_retries = settings.llm_max_retries
        self.retry_delay = settings.llm_retry_delay
        
        self.client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=settings.llm_api_key or "not-needed",
            timeout=self.timeout,
        )

    async def is_reachable(self) -> bool:
        """Verifica si el LLM es accesible (timeout corto, no bloquea la UI)."""
        health_timeout = settings.llm_health_timeout
        try:
            await asyncio.wait_for(
                self.client.models.list(),
                timeout=health_timeout,
            )
            return True
        except (APITimeoutError, APIConnectionError, asyncio.TimeoutError):
            log_hub.log(
                "LLM no alcanzable",
                category="llm",
                level="WARNING",
                details={"url": self.base_url},
            )
            return False
        except Exception:
            return False

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Llamada a chat con reintentos automáticos."""
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        last_error: Exception | None = None

        for attempt in range(self.max_retries):
            try:
                log_hub.log(
                    f"Llamada al LLM (intento {attempt + 1}/{self.max_retries})",
                    category="llm",
                    details={
                        "model": self.model,
                        "tools_enabled": bool(tools),
                        "messages": len(messages),
                    },
                )

                response = await asyncio.wait_for(
                    self.client.chat.completions.create(**kwargs),
                    timeout=self.timeout,
                )
                message = response.choices[0].message

                tool_calls = None
                if message.tool_calls:
                    tool_calls = normalize_tool_calls(
                        [
                            {
                                "id": call.id,
                                "function": {
                                    "name": call.function.name,
                                    "arguments": call.function.arguments,
                                },
                            }
                            for call in message.tool_calls
                        ]
                    )

                return {
                    "role": message.role or "assistant",
                    "content": message.content or "",
                    "tool_calls": tool_calls,
                }

            except asyncio.TimeoutError as exc:
                last_error = exc
                log_hub.log(
                    f"Timeout LLM en intento {attempt + 1}",
                    category="llm",
                    level="WARNING",
                    details={"timeout": self.timeout},
                )
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                else:
                    raise LLMTimeoutException(f"LLM timeout después de {self.max_retries} intentos") from exc

            except (APIConnectionError, APITimeoutError) as exc:
                last_error = exc
                log_hub.log(
                    f"Error conexión LLM en intento {attempt + 1}",
                    category="llm",
                    level="WARNING",
                    details={"error": str(exc)},
                )
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                else:
                    raise LLMConnectionException(
                        f"No se pudo conectar con LLM después de {self.max_retries} intentos"
                    ) from exc

            except BadRequestError as exc:
                recovered = _recover_groq_tool_use_failure(exc)
                if recovered is not None:
                    log_hub.log(
                        "Tool call Groq recuperada",
                        category="llm",
                        level="WARNING",
                        details={"tool_calls": len(recovered.get("tool_calls") or [])},
                    )
                    return recovered
                log_hub.log(
                    f"BadRequest LLM: {str(exc)}",
                    category="llm",
                    level="ERROR",
                    details={"error": str(exc)},
                )
                raise LLMException(f"Error LLM BadRequest: {exc}") from exc

            except Exception as exc:
                last_error = exc
                log_hub.log(
                    f"Error inesperado LLM: {str(exc)}",
                    category="llm",
                    level="ERROR",
                    details={"error": str(exc)},
                )
                raise LLMException(f"Error inesperado en LLM: {exc}") from exc

        # Si llegamos aquí, todos los intentos fallaron
        raise LLMException(f"Error LLM después de {self.max_retries} intentos: {last_error}")


# Parsea argumentos de herramienta desde varios formatos (dict, JSON string, etc.)
# Siempre devuelve un dict; nunca None ni otros tipos.
def parse_tool_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return {}
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            return {"input": raw}
        if isinstance(parsed, dict):
            return parsed
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed[0]
        return {}
    return {}


# Añade una llamada de herramienta a la lista evitando duplicados
def _append_tool_call(
    tool_calls: list[dict[str, Any]],
    seen: set[str],
    name: str,
    arguments: dict[str, Any],
) -> None:
    signature = f"{name}:{json.dumps(arguments, sort_keys=True)}"
    if signature in seen:
        return
    seen.add(signature)
    tool_calls.append(
        {
            "id": f"call_{len(tool_calls)}",
            "function": {"name": name, "arguments": arguments},
        }
    )


def _coerce_json_args(parsed: Any) -> dict[str, Any] | None:
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
        return parsed[0]
    return None


# Convierte JSON a dict con manejo de errores
def _parse_json_args(args_json: str) -> dict[str, Any] | None:
    def load(value: str) -> Any:
        return json.loads(value)

    candidates = [args_json]
    if '\\"' in args_json:
        candidates.append(f'"{args_json}"')

    for candidate in candidates:
        try:
            parsed = load(candidate)
        except json.JSONDecodeError:
            continue

        coerced = _coerce_json_args(parsed)
        if coerced is not None:
            return coerced

        if isinstance(parsed, str):
            try:
                nested = load(parsed)
            except json.JSONDecodeError:
                continue
            coerced = _coerce_json_args(nested)
            if coerced is not None:
                return coerced

    return None


def extract_text_tool_calls(content: str) -> list[dict[str, Any]] | None:
    """Fallback para tool calls en texto (Groq, modelos sin function calling nativo)."""
    tool_calls: list[dict[str, Any]] = []
    seen: set[str] = set()

    patterns = [
        # Groq: <function=name [{"query": "..."}](https://...) </function>
        r"<function=(\w+)\s+(\[.*?\]|\{.*?\})\s*(?:\([^)]*\))?\s*(?:></function>|</function>)?",
        # Groq: <function=name "{\"query\": \"...\"}</function>
        r"<function=(\w+)\s+\"?(\{(?:\\.|[^{}])*?\})\"?\s*(?:></function>|</function>)?",
        # Groq: <function=name "{\"query\": \"...\"}"></function>
        r"<function=(\w+)\s+(\"(?:\\.|[^\"\\])*\")\s*(?:></function>|</function>)?",
        # Groq: <function=name={"query": "..."}></function>
        r"<function=(\w+)=(\{.*?\})\s*(?:></function>|</function>)?",
        # Groq: <function=name</function [{"path": "..."}]>
        r"<function=(\w+)</function\s*(\[.*?\]|\{.*?\})\s*>?",
        # Groq: name>{json}, name({json}), name,{json}, name[]{json}, name={json}, etc.
        r"<function=(\w+)[>\(\s,\[\]=]*(\{.*?\})",
    ]

    for pattern in patterns:
        for name, args_json in re.findall(pattern, content, re.DOTALL):
            arguments = _parse_json_args(args_json)
            if arguments is not None:
                _append_tool_call(tool_calls, seen, name, arguments)

    # XML-style: <web_search [{"query": "..."}]</web_search>
    for name, args_json in re.findall(
        r"<(\w+)\s*(\[.*?\]|\{.*?\})\s*</\1>",
        content,
        re.DOTALL,
    ):
        arguments = _parse_json_args(args_json)
        if arguments is not None:
            _append_tool_call(tool_calls, seen, name, arguments)

    # Prompt: <tool_call>{"name": "...", "arguments": {...}}</tool_call>
    for match in re.findall(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", content, re.DOTALL):
        try:
            parsed = json.loads(match)
            _append_tool_call(
                tool_calls,
                seen,
                parsed.get("name", ""),
                parsed.get("arguments", {}),
            )
        except json.JSONDecodeError:
            continue

    return normalize_tool_calls(tool_calls) or None


# Extrae el payload de error de excepciones BadRequest del LLM
def _extract_error_payload(exc: BadRequestError) -> dict[str, Any]:
    body: Any = exc.body
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            body = {}
    if not isinstance(body, dict):
        body = {}

    error = body.get("error", {})
    if isinstance(error, dict) and error.get("failed_generation"):
        return error

    match = re.search(r"'failed_generation':\s*'([^']*)'", str(exc))
    if match:
        return {"code": "tool_use_failed", "failed_generation": match.group(1)}

    return error if isinstance(error, dict) else {}


# Intenta recuperar el contenido generado de un error de tool use de Groq
def _recover_groq_tool_use_failure(exc: BadRequestError) -> dict[str, Any] | None:
    error = _extract_error_payload(exc)
    if error.get("code") != "tool_use_failed":
        return None

    failed_generation = error.get("failed_generation", "")
    tool_calls = extract_text_tool_calls(failed_generation)
    if not tool_calls:
        return None

    return {
        "role": "assistant",
        "content": "",
        "tool_calls": tool_calls,
    }
