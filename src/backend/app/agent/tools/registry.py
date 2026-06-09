import ast
import json
import math
import operator
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import settings
from app.exceptions import (
    InvalidToolArgumentsException,
    SecurityException,
    ToolException,
    InvalidPDFException,
)
from log_ui.backend.logging_hub import log_hub
from app.services.documents import extract_pdf_text, list_pdf_documents, resolve_pdf_path
from app.validators import validate_string_arg, validate_int_arg, validate_path_arg
from app.agent.tools.new_tools import (
    _search_files,
    _search_pdf_content,
    _json_processor,
    _csv_analyzer,
    _file_operations,
    _text_processor,
    _http_request,
    _directory_tree,
    _read_multiple_files,
    _edit_text_file,
    _workspace_stats,
)


ToolHandler = Callable[[dict[str, Any]], str]


class ToolRegistry:
    # Inicializa el registro vacío de herramientas y sus manejadores
    def __init__(self) -> None:
        self._tools: dict[str, dict[str, Any]] = {}
        self._handlers: dict[str, ToolHandler] = {}

    # Registra una nueva herramienta con su descripción, parámetros y manejador
    def register(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        handler: ToolHandler,
    ) -> None:
        self._tools[name] = {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        }
        self._handlers[name] = handler

    # Devuelve las definiciones de todas las herramientas en formato OpenAI
    def get_definitions(self) -> list[dict[str, Any]]:
        return list(self._tools.values())

    # Devuelve información básica de todas las herramientas disponibles
    def get_info(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool["function"]["name"],
                "description": tool["function"]["description"],
                "parameters": tool["function"]["parameters"],
            }
            for tool in self._tools.values()
        ]

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        """Ejecuta una herramienta con manejo de errores mejorado."""
        handler = self._handlers.get(name)
        if not handler:
            error_msg = f"Herramienta '{name}' no encontrada."
            log_hub.log(error_msg, category="tool", level="ERROR")
            return f"Error: {error_msg}"
        
        try:
            return handler(arguments)
        except InvalidToolArgumentsException as exc:
            error_msg = f"Argumentos inválidos para '{name}': {exc}"
            log_hub.log(error_msg, category="tool", level="WARNING")
            return f"Error: {error_msg}"
        except SecurityException as exc:
            error_msg = f"Error de seguridad en '{name}': {exc}"
            log_hub.log(error_msg, category="tool", level="ERROR")
            return f"Error: {error_msg}"
        except (ToolException, InvalidPDFException) as exc:
            error_msg = f"Error en herramienta '{name}': {exc}"
            log_hub.log(error_msg, category="tool", level="ERROR")
            return f"Error: {error_msg}"
        except Exception as exc:
            error_msg = f"Error inesperado en '{name}': {exc}"
            log_hub.log(error_msg, category="tool", level="ERROR", details={"exc_type": type(exc).__name__})
            return f"Error: {error_msg}"


def _safe_resolve_path(relative_path: str) -> Path:
    """Resuelve una ruta de forma segura contra path traversal."""
    workspace = settings.workspace_path
    target = (workspace / relative_path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise SecurityException("Intento de acceso fuera del workspace permitido.")
    return target


def _calculator(args: dict[str, Any]) -> str:
    """Evalúa expresiones matemáticas de forma segura."""
    expression = validate_string_arg(args, "expression", min_length=1, max_length=500)

    allowed_ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }
    allowed_names = {k: getattr(math, k) for k in dir(math) if not k.startswith("_")}

    def eval_node(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp):
            op = allowed_ops.get(type(node.op))
            if op is None:
                raise ValueError("Operador no permitido.")
            return op(eval_node(node.left), eval_node(node.right))
        if isinstance(node, ast.UnaryOp):
            op = allowed_ops.get(type(node.op))
            if op is None:
                raise ValueError("Operador unario no permitido.")
            return op(eval_node(node.operand))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("Solo se permiten funciones simples.")
            func = allowed_names.get(node.func.id)
            if func is None:
                raise ValueError(f"Función no permitida: {node.func.id}")
            evaluated_args = [eval_node(arg) for arg in node.args]
            return float(func(*evaluated_args))
        if isinstance(node, ast.Name):
            if node.id in allowed_names:
                return float(allowed_names[node.id])
            raise ValueError(f"Nombre no permitido: {node.id}")
        raise ValueError("Expresión no soportada.")

    try:
        tree = ast.parse(expression, mode="eval")
        result = eval_node(tree)
        if result == int(result):
            return str(int(result))
        return str(round(result, 10))
    except (ValueError, TypeError) as exc:
        raise ToolException(f"Cálculo inválido: {exc}") from exc


def _resolve_timezone(tz_name: str) -> tzinfo:
    normalized = tz_name.strip()
    if not normalized or normalized.upper() in {"UTC", "GMT", "Z"}:
        return timezone.utc

    aliases = {
        "EST": "America/New_York",
        "EDT": "America/New_York",
        "CST": "America/Chicago",
        "CDT": "America/Chicago",
        "MST": "America/Denver",
        "MDT": "America/Denver",
        "PST": "America/Los_Angeles",
        "PDT": "America/Los_Angeles",
        "CET": "Europe/Madrid",
        "CEST": "Europe/Madrid",
    }
    key = aliases.get(normalized.upper(), normalized)
    try:
        return ZoneInfo(key)
    except ZoneInfoNotFoundError as exc:
        raise InvalidToolArgumentsException(f"Zona horaria inválida: {tz_name}") from exc


def _get_datetime(args: dict[str, Any]) -> str:
    """Retorna fecha/hora actual en la zona horaria solicitada."""
    timezone_arg = args.get("timezone", "UTC")
    if timezone_arg is None:
        tz_name = "UTC"
    elif isinstance(timezone_arg, str):
        tz_name = timezone_arg.strip() or "UTC"
    else:
        tz_name = str(timezone_arg)

    tz = _resolve_timezone(tz_name)
    now = datetime.now(tz)
    now_utc = datetime.now(timezone.utc)
    return json.dumps(
        {
            "datetime": now.isoformat(),
            "datetime_utc": now_utc.isoformat(),
            "timezone": tz_name,
            "timestamp": int(now.timestamp()),
            "weekday": now.strftime("%A"),
        },
        ensure_ascii=False,
    )


def _read_file(args: dict[str, Any]) -> str:
    """Lee contenido de un archivo del workspace."""
    path = validate_path_arg(args, "path", required=True)
    
    try:
        target = _safe_resolve_path(path)
        
        if not target.exists():
            raise ToolException(f"Archivo '{path}' no existe.")
        if not target.is_file():
            raise ToolException(f"'{path}' no es un archivo.")
        
        content = target.read_text(encoding="utf-8", errors="replace")
        
        if len(content) > 8000:
            return content[:8000] + "\n\n... (contenido truncado)"
        return content
    except SecurityException:
        raise
    except OSError as exc:
        raise ToolException(f"Error leyendo archivo '{path}': {exc}") from exc


def _write_file(args: dict[str, Any]) -> str:
    """Escribe contenido en un archivo del workspace."""
    path = validate_path_arg(args, "path", required=True)
    content = validate_string_arg(args, "content", required=True, min_length=1, max_length=100000)
    
    try:
        target = _safe_resolve_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Archivo '{path}' escrito correctamente ({len(content)} caracteres)."
    except SecurityException:
        raise
    except OSError as exc:
        raise ToolException(f"Error escribiendo archivo '{path}': {exc}") from exc


def _list_directory(args: dict[str, Any]) -> str:
    """Lista archivos y carpetas en un directorio."""
    path = validate_path_arg(args, "path", required=False) or "."
    
    try:
        target = _safe_resolve_path(path)
        
        if not target.exists():
            raise ToolException(f"Directorio '{path}' no existe.")
        if not target.is_dir():
            raise ToolException(f"'{path}' no es un directorio.")
        
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        lines = []
        for entry in entries[:100]:
            kind = "dir" if entry.is_dir() else "file"
            lines.append(f"[{kind}] {entry.name}")
        if len(entries) > 100:
            lines.append(f"... y {len(entries) - 100} entradas más")
        return "\n".join(lines) if lines else "(directorio vacío)"
    except SecurityException:
        raise
    except OSError as exc:
        raise ToolException(f"Error listando directorio '{path}': {exc}") from exc


def _list_pdfs(args: dict[str, Any]) -> str:
    """Lista los PDFs subidos por el usuario."""
    docs = list_pdf_documents()
    if not docs:
        return "No hay PDFs en el workspace."
    lines = ["PDFs disponibles (usa read_pdf con el filename exacto):"]
    for doc in docs:
        lines.append(
            f"- {doc['filename']} ({doc['pages']} páginas, ruta: {doc['path']})"
        )
    return "\n".join(lines)


def _read_pdf(args: dict[str, Any]) -> str:
    """Lee y extrae texto de un PDF subido."""
    filename = validate_string_arg(args, "filename", min_length=1, max_length=255)
    page_start = validate_int_arg(args, "page_start", default=1, min_value=1)
    page_end = validate_int_arg(args, "page_end", required=False, min_value=1) or None
    
    try:
        target = resolve_pdf_path(filename)
        
        if not target.exists():
            raise ToolException(f"PDF '{filename}' no encontrado.")
        
        try:
            return extract_pdf_text(target, page_start=page_start, page_end=page_end)
        except Exception as exc:
            raise InvalidPDFException(f"Error procesando PDF '{filename}': {exc}") from exc
    except (InvalidToolArgumentsException, SecurityException, InvalidPDFException):
        raise
    except Exception as exc:
        raise ToolException(f"Error leyendo PDF '{filename}': {exc}") from exc


def _web_search(args: dict[str, Any]) -> str:
    """Busca información en internet usando DuckDuckGo."""
    query = validate_string_arg(args, "query", min_length=1, max_length=500)
    
    try:
        from ddgs import DDGS
        
        results = list(DDGS().text(query, max_results=5))
        if not results:
            return f"No se encontraron resultados para: {query}"
        
        parts = [f"Consulta: {query}", "\nResultados:"]
        for i, result in enumerate(results, 1):
            title = result.get("title", "Sin título")
            body = result.get("body", "")[:150]
            parts.append(f"{i}. {title}\n   {body}...")
        
        return "\n".join(parts)
    except ImportError as exc:
        raise ToolException("Librería 'ddgs' no disponible.") from exc
    except Exception as exc:
        raise ToolException(f"Error en búsqueda web: {exc}") from exc


def create_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        name="calculator",
        description="Evalúa expresiones matemáticas de forma segura (suma, resta, multiplicación, división, potencias, funciones math).",
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Expresión matemática, ej: '2 + 2 * 3' o 'sqrt(16)'",
                }
            },
            "required": ["expression"],
        },
        handler=_calculator,
    )

    registry.register(
        name="get_datetime",
        description="Obtiene la fecha y hora actual. Acepta zonas IANA (Europe/Madrid) o alias comunes (CET, EST).",
        parameters={
            "type": "object",
            "properties": {
                "timezone": {
                    "type": "string",
                    "description": "Zona horaria IANA o alias (UTC, Europe/Madrid, CET, EST...). Default: UTC",
                }
            },
        },
        handler=_get_datetime,
    )

    registry.register(
        name="read_file",
        description="Lee el contenido de un archivo dentro del workspace del agente.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta relativa al workspace, ej: 'notas.txt'",
                }
            },
            "required": ["path"],
        },
        handler=_read_file,
    )

    registry.register(
        name="write_file",
        description="Escribe o crea un archivo dentro del workspace del agente.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta relativa al workspace",
                },
                "content": {
                    "type": "string",
                    "description": "Contenido a escribir en el archivo",
                },
            },
            "required": ["path", "content"],
        },
        handler=_write_file,
    )

    registry.register(
        name="list_directory",
        description="Lista archivos y carpetas en un directorio del workspace.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta relativa al workspace. Default: '.'",
                }
            },
        },
        handler=_list_directory,
    )

    registry.register(
        name="list_pdfs",
        description=(
            "Lista los PDFs del workspace. "
            "Solo invocar cuando el usuario pregunte explícitamente por documentos o PDFs."
        ),
        parameters={"type": "object", "properties": {}},
        handler=_list_pdfs,
    )

    registry.register(
        name="read_pdf",
        description=(
            "Lee y extrae texto de un PDF del workspace. "
            "Solo invocar cuando el usuario pida leer, resumir o analizar un PDF concreto."
        ),
        parameters={
            "type": "object",
            "properties": {
                "filename": {
                    "type": "string",
                    "description": (
                        "Nombre del PDF: 'informe.pdf' o 'pdfs/informe.pdf'. "
                        "Usa el filename exacto de la lista de documentos disponibles."
                    ),
                },
                "page_start": {
                    "type": "integer",
                    "description": "Primera página a leer (1-indexed). Default: 1",
                },
                "page_end": {
                    "type": "integer",
                    "description": "Última página a leer (inclusive). Default: todas",
                },
            },
            "required": ["filename"],
        },
        handler=_read_pdf,
    )

    registry.register(
        name="web_search",
        description="Busca información en internet usando DuckDuckGo (resumen y temas relacionados).",
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta de búsqueda",
                }
            },
            "required": ["query"],
        },
        handler=_web_search,
    )

    # ========== NUEVAS HERRAMIENTAS ==========

    registry.register(
        name="search_files",
        description="Busca archivos en workspace por nombre o contenido.",
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Palabra clave a buscar en nombres o contenido",
                },
                "file_type": {
                    "type": "string",
                    "description": "Extensión de archivo (txt, py, pdf). Default: todos",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Máximo de resultados. Default: 20, Max: 100",
                },
            },
            "required": ["query"],
        },
        handler=_search_files,
    )

    registry.register(
        name="search_pdf_content",
        description="Busca texto específico dentro de PDFs disponibles.",
        parameters={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Texto a buscar en PDFs",
                },
                "pdf_name": {
                    "type": "string",
                    "description": "PDF específico (ej: 'informe.pdf'). Default: todos",
                },
                "context_lines": {
                    "type": "integer",
                    "description": "Líneas de contexto alrededor del match. Default: 2",
                },
            },
            "required": ["query"],
        },
        handler=_search_pdf_content,
    )

    registry.register(
        name="directory_tree",
        description="Muestra un arbol compacto de carpetas y archivos del workspace con profundidad configurable.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directorio relativo al workspace. Default: '.'",
                },
                "max_depth": {
                    "type": "integer",
                    "description": "Profundidad maxima. Default: 2, Max: 5",
                },
                "max_entries": {
                    "type": "integer",
                    "description": "Maximo de entradas. Default: 120, Max: 500",
                },
            },
        },
        handler=_directory_tree,
    )

    registry.register(
        name="read_multiple_files",
        description="Lee varios archivos de texto del workspace en una sola llamada, con truncado por archivo.",
        parameters={
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Lista de rutas relativas al workspace. Maximo: 10",
                },
                "max_chars_per_file": {
                    "type": "integer",
                    "description": "Caracteres maximos por archivo. Default: 4000, Max: 12000",
                },
            },
            "required": ["paths"],
        },
        handler=_read_multiple_files,
    )

    registry.register(
        name="edit_text_file",
        description="Edita archivos de texto: append, prepend o replace con limite de reemplazos.",
        parameters={
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta relativa al workspace",
                },
                "operation": {
                    "type": "string",
                    "description": "append | prepend | replace",
                },
                "text": {
                    "type": "string",
                    "description": "Texto para append/prepend",
                },
                "old_text": {
                    "type": "string",
                    "description": "Texto a buscar para replace",
                },
                "new_text": {
                    "type": "string",
                    "description": "Texto nuevo para replace",
                },
                "max_replacements": {
                    "type": "integer",
                    "description": "Maximo de reemplazos. Default: 1, Max: 100",
                },
            },
            "required": ["path", "operation"],
        },
        handler=_edit_text_file,
    )

    registry.register(
        name="workspace_stats",
        description="Resume numero de archivos, tamano total, extensiones principales y archivos mas grandes del workspace.",
        parameters={
            "type": "object",
            "properties": {
                "max_biggest": {
                    "type": "integer",
                    "description": "Cuantos archivos grandes listar. Default: 10, Max: 50",
                },
            },
        },
        handler=_workspace_stats,
    )

    registry.register(
        name="json_processor",
        description="Valida, formatea y transforma JSON.",
        parameters={
            "type": "object",
            "properties": {
                "json_data": {
                    "type": "string",
                    "description": "JSON a procesar",
                },
                "operation": {
                    "type": "string",
                    "description": "format | minify | validate | keys | count",
                },
            },
            "required": ["json_data", "operation"],
        },
        handler=_json_processor,
    )

    registry.register(
        name="csv_analyzer",
        description="Analiza archivos CSV (estadísticas, filtros, muestreo).",
        parameters={
            "type": "object",
            "properties": {
                "csv_path": {
                    "type": "string",
                    "description": "Ruta al archivo CSV",
                },
                "operation": {
                    "type": "string",
                    "description": "info | sample | stats | filter",
                },
                "filters": {
                    "type": "object",
                    "description": "Filtros para operation 'filter' (ej: {'column': 'value'})",
                },
            },
            "required": ["csv_path", "operation"],
        },
        handler=_csv_analyzer,
    )

    registry.register(
        name="file_operations",
        description="Operaciones avanzadas: copiar, mover, eliminar archivos.",
        parameters={
            "type": "object",
            "properties": {
                "operation": {
                    "type": "string",
                    "description": "copy | move | delete | info",
                },
                "path": {
                    "type": "string",
                    "description": "Ruta del archivo (relativa al workspace)",
                },
                "destination": {
                    "type": "string",
                    "description": "Ruta destino (para copy/move)",
                },
            },
            "required": ["operation", "path"],
        },
        handler=_file_operations,
    )

    registry.register(
        name="text_processor",
        description="Procesa y analiza texto (contar palabras, extraer patrones, resumir).",
        parameters={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Texto a procesar",
                },
                "operation": {
                    "type": "string",
                    "description": "word_count | extract_emails | extract_urls | extract_numbers | extract_hashtags | summary | remove_whitespace | uppercase | lowercase",
                },
            },
            "required": ["text", "operation"],
        },
        handler=_text_processor,
    )

    registry.register(
        name="http_request",
        description="Realiza requests HTTP seguras (GET, POST, PUT, DELETE, PATCH).",
        parameters={
            "type": "object",
            "properties": {
                "method": {
                    "type": "string",
                    "description": "GET, POST, PUT, DELETE, PATCH, HEAD",
                },
                "url": {
                    "type": "string",
                    "description": "URL completa (http:// o https://)",
                },
                "headers": {
                    "type": "object",
                    "description": "Headers HTTP opcionales",
                },
                "body": {
                    "type": "string",
                    "description": "Body JSON para POST/PUT/PATCH",
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout en segundos. Default: 10, Max: 60",
                },
            },
            "required": ["method", "url"],
        },
        handler=_http_request,
    )

    return registry
