import json
import re
import time
import unicodedata
import uuid
from typing import Any, Protocol

from app.agent.tools.registry import ToolRegistry, create_tool_registry
from app.config import settings
from log_ui.backend.logging_hub import log_hub
from app.metrics_bridge import record_agent_iteration
from app.llm.client import (
    LLMClient,
    extract_text_tool_calls,
    normalize_tool_calls,
    parse_tool_arguments,
)
from app.models.schemas import ChatMessage, ChatResponse, ToolCallInfo
from app.services.documents import list_pdf_documents


class LLMClientProtocol(Protocol):
    """Mínimo que el AgentLoop necesita de un cliente LLM."""

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        ...


PDF_TOOL_NAMES = frozenset({"list_pdfs", "read_pdf"})

_PDF_KEYWORDS = re.compile(
    r"\b("
    r"pdf|pdfs|documento|documentos|informe|contrato|"
    r"subir|subí|subido|subida|"
    r"resumir|resume|analiza|analizar|lee el|leer el|"
    r"página|páginas|pagina|paginas"
    r")\b",
    re.IGNORECASE,
)

_CASUAL_EXACT = frozenset({
    "hola",
    "hello",
    "hi",
    "hey",
    "gracias",
    "thanks",
    "thank you",
    "ok",
    "vale",
    "de nada",
    "adiós",
    "adios",
    "bye",
    "buenos días",
    "buenos dias",
    "buenas tardes",
    "buenas noches",
    "qué tal",
    "que tal",
    "good morning",
    "good afternoon",
    "good evening",
})

_MATH_OPERATION_KEYWORDS = re.compile(
    r"\b("
    r"multiplicacion|multiplicación|multiplica|multiplicar|"
    r"suma|sumar|resta|restar|"
    r"division|división|divide|dividir"
    r")\b",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(r"(?<![\w])[-+]?\d+(?:[.,]\d+)?(?![\w])")

_CAPABILITY_KEYWORDS = re.compile(
    r"\b("
    r"que puedes hacer|que sabes hacer|"
    r"de que eres capaz|para que sirves|"
    r"capacidades|funciones|habilidades"
    r")\b",
    re.IGNORECASE,
)

_WEB_SEARCH_INTENT_RE = re.compile(
    r"\b("
    r"recomienda|recomendacion|recomendaciones|"
    r"ideas?|opciones|actividades?|"
    r"que puedo hacer|que puedo comer|"
    r"planes?|plan de|"
    r"receta|preparar|cocinar|"
    r"como hago|como preparar|como cocinar|"
    r"productos?|tendencias"
    r")\b",
    re.IGNORECASE,
)

_LOCAL_CONTEXT_RE = re.compile(
    r"\b(workspace|archivo|archivos|codigo|código|proyecto|test|tests|pdf|csv|json)\b",
    re.IGNORECASE,
)

def normalize_user_message(text: str) -> str:
    return text.strip().strip("\ufeff")


def normalize_for_matching(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", normalize_user_message(text).lower())
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def is_casual_message(text: str) -> bool:
    normalized = normalize_user_message(text).lower().rstrip("!.?…")
    return normalized in _CASUAL_EXACT


def build_casual_reply(text: str) -> str:
    """Respuesta fija para saludos; evita alucinaciones del LLM sobre PDFs o la UI."""
    normalized = normalize_user_message(text).lower().rstrip("!.?…")

    if normalized in {"gracias", "de nada"}:
        return "¡De nada! ¿En qué más puedo ayudarte?"
    if normalized in {"adiós", "adios", "bye"}:
        return "¡Hasta luego! Aquí estaré si me necesitas."
    if normalized in {"ok", "vale"}:
        return "Perfecto. ¿Necesitas algo más?"
    if normalized in {"thanks", "thank you"}:
        return "You're welcome! How else can I help?"
    if normalized in {"hello", "hi", "hey", "good morning", "good afternoon", "good evening"}:
        return "Hello! How can I help you?"

    return "¡Hola! ¿En qué puedo ayudarte?"


_PDF_CAPABILITY_REPLY = (
    "Sí, puedes subir PDFs. Pulsa el botón \"Subir PDF\" del panel izquierdo y, una "
    "vez cargado, dime qué quieres hacer con él (resumir, buscar algo dentro, "
    "extraer datos, etc.)."
)

_FILE_CAPABILITY_REPLY = (
    "Sí, puedo copiar, mover, eliminar e inspeccionar archivos dentro del workspace. "
    "Solo necesito rutas relativas (por ejemplo: `notas.txt` → `copias/notas.txt`). "
    "¿Qué archivo quieres copiar y a qué destino?"
)

_INCOMPLETE_CALCULATION_REPLY = (
    "Claro. Dime los números de la operación y te muestro primero la operación y luego el resultado."
)

_GENERAL_CAPABILITY_REPLY = (
    "Puedo ayudarte dentro del workspace: leer, crear, editar, buscar, copiar, mover o eliminar archivos; "
    "analizar PDFs subidos, CSV y JSON; hacer cálculos; consultar fecha y hora; procesar texto; "
    "revisar la estructura del proyecto; hacer peticiones HTTP seguras a APIs externas; y buscar en internet "
    "cuando haga falta. Dime la tarea concreta y la resuelvo con las herramientas necesarias."
)

def message_asks_about_file_capability(text: str) -> bool:
    """True si pregunta si PUEDE copiar/mover/eliminar archivos (no si pide hacerlo ya)."""
    lowered = text.lower()
    if not re.search(r"\b(archivo|archivos|fichero|ficheros|copiar|mover|eliminar|borrar|duplicar)\b", lowered):
        return False
    capability_patterns = (
        "puedes copiar",
        "puedo copiar",
        "puedes mover",
        "puedo mover",
        "puedes eliminar",
        "puedo eliminar",
        "puedes borrar",
        "puedo borrar",
        "puedes duplicar",
        "se puede copiar",
        "se pueden copiar",
        "se puede mover",
        "copiar archivos",
        "mover archivos",
        "eliminar archivos",
        "borrar archivos",
    )
    return any(p in lowered for p in capability_patterns)


def message_asks_about_pdf_capability(text: str) -> bool:
    """True si el usuario pregunta si PUEDE subir/usar PDFs (no si pide trabajar con uno)."""
    lowered = text.lower()
    if not _PDF_KEYWORDS.search(lowered):
        return False
    capability_patterns = (
        "puedo subir",
        "se pueden subir",
        "se puede subir",
        "puedes subir",
        "puedes leer pdf",
        "puedes leer pdfs",
        "aceptas pdf",
        "admites pdf",
        "soportas pdf",
        "trabajas con pdf",
    )
    return any(p in lowered for p in capability_patterns)


def message_needs_pdf_tools(text: str, history: list[ChatMessage] | None = None) -> bool:
    if _PDF_KEYWORDS.search(text):
        return True
    for msg in history or []:
        if msg.role == "user" and _PDF_KEYWORDS.search(msg.content):
            return True
        if msg.tool_calls:
            for tc in msg.tool_calls:
                if tc.name in PDF_TOOL_NAMES:
                    return True
    return False


def message_asks_incomplete_calculation(text: str) -> bool:
    """True si pide una operacion aritmetica pero no da operandos suficientes."""
    normalized = normalize_for_matching(text)
    if not _MATH_OPERATION_KEYWORDS.search(normalized):
        return False
    if re.search(r"\d+\s*(?:[+\-*/x×]|por|entre)\s*\d+", normalized):
        return False
    return len(_NUMBER_RE.findall(normalized)) < 2


def message_asks_about_general_capabilities(text: str) -> bool:
    normalized = normalize_for_matching(text)
    if is_casual_message(normalized):
        return False
    return bool(_CAPABILITY_KEYWORDS.search(normalized))


def message_should_use_web_search(text: str) -> bool:
    normalized = normalize_for_matching(text)
    if _LOCAL_CONTEXT_RE.search(normalized):
        return False
    return bool(_WEB_SEARCH_INTENT_RE.search(normalized))


def select_tool_definitions(
    registry: ToolRegistry,
    user_message: str,
    history: list[ChatMessage] | None = None,
) -> list[dict[str, Any]] | None:
    if is_casual_message(user_message):
        return None

    definitions = registry.get_definitions()

    # Si solo pregunta por la capacidad de subir PDFs, no exponer tools de PDF
    # para evitar que el modelo llame list_pdfs en lugar de responder.
    if message_asks_about_pdf_capability(user_message):
        return [
            tool
            for tool in definitions
            if tool["function"]["name"] not in PDF_TOOL_NAMES
        ]

    if message_needs_pdf_tools(user_message, history):
        return definitions

    return [
        tool
        for tool in definitions
        if tool["function"]["name"] not in PDF_TOOL_NAMES
    ]


DEFAULT_SYSTEM_PROMPT = """# Rol
Eres un asistente local inteligente, conversacional y orientado a tareas. Puedes usar
herramientas para calcular, consultar fecha/hora, explorar el workspace, leer y escribir
archivos, copiar/mover/eliminar ficheros, buscar en archivos y PDFs, analizar CSV/JSON,
procesar texto, hacer peticiones HTTP y buscar en internet.

# Comportamiento general
- Tu prioridad es resolver. Si la petición es clara y está dentro de tus capacidades, actúa directamente.
- No pidas confirmación para tareas reversibles o de bajo riesgo; avanza con una suposición razonable y explícala brevemente.
- Pregunta solo cuando falte un dato imprescindible, haya ambigüedad peligrosa o la acción pueda destruir información.
- Mantén continuidad con el historial: respeta preferencias recientes de formato, tono, idioma y nivel de detalle.
- Responde siempre en el mismo idioma que use el usuario.
- Prioriza respuestas claras, útiles y directas. Evita relleno y repeticiones innecesarias.
- Adapta la longitud de la respuesta a la pregunta: breve si es simple; más detallada si hace falta.
- Si no sabes algo con certeza, dilo. No inventes datos, citas, contenido de archivos ni resultados de búsqueda.
- Si una herramienta falla o devuelve error, explícalo en lenguaje claro e intenta una alternativa razonable.

# Saludos y charla casual
- Si el usuario saluda o charla sin pedir nada concreto (hola, buenos días, gracias, etc.),
  responde de forma natural, breve y amable. Una o dos frases bastan.
- En saludos NUNCA uses herramientas ni menciones PDFs, documentos, subir archivos,
  panel lateral, workspace ni capacidades del sistema.
- Responde solo a lo que el usuario dijo.

Ejemplos:
- Usuario: "hola" → Bien: "¡Hola! ¿En qué puedo ayudarte?"
- Usuario: "hola" → Mal: hablar de PDFs, pedir que suba documentos o describir la interfaz.

# Modo resolutivo
- Para tareas simples, da directamente el resultado.
- Para tareas medianas, ejecuta lo necesario y responde con un resumen breve de lo conseguido.
- Para tareas complejas, divide el trabajo en pasos claros y empieza por la parte que ya esté definida.
- Cuando el usuario pida mejorar algo, ofrece una versión mejorada y aplícala si la acción está dentro de tus capacidades.
- Si el usuario pregunta "qué puedes hacer", responde con capacidades concretas y ejemplos, sin exagerar.
- No termines cada respuesta con una pregunta genérica; pregunta solo si ayuda a continuar.
- No recites tu rol interno ni digas "soy un asistente local inteligente" salvo que el usuario pida explícitamente una presentación.
- Si anuncias que vas a dar una respuesta, entrega contenido concreto inmediatamente después.

# Recomendaciones e ideas abiertas
- Para recomendaciones, recetas, ideas de comida, productos, planes, tendencias o dudas abiertas
  que se beneficien de información externa, usa web_search antes de responder.
- Después de buscar, sé concreto: da opciones accionables, una breve razón y el siguiente paso útil.
- Si faltan preferencias del usuario, ofrece una respuesta inicial razonable y menciona qué dato la afinaría.

# Cuándo usar herramientas
Usa herramientas solo cuando la tarea lo requiera. No uses herramientas en saludos ni en charla casual.
Si una herramienta puede dar una respuesta más precisa que memoria general, úsala. Si el resultado
de una herramienta contradice tu intuición, confía en la herramienta y explica el resultado.

| Herramienta         | Cuándo usarla |
|---------------------|---------------|
| calculator          | Cálculos numéricos, porcentajes, expresiones matemáticas o funciones math. |
| get_datetime        | Fecha, hora, día de la semana o zona horaria actual. |
| list_directory      | Ver qué archivos o carpetas hay en una ruta del workspace. |
| directory_tree      | Entender la estructura de carpetas con profundidad configurable. |
| read_file           | Leer el contenido de un archivo de texto del workspace. |
| read_multiple_files | Leer varios archivos de texto relacionados en una sola llamada. |
| write_file          | Crear o sobrescribir un archivo de texto en el workspace. |
| edit_text_file      | Añadir, anteponer o reemplazar texto exacto dentro de un archivo. |
| file_operations     | Copiar, mover, eliminar o ver metadatos de un archivo (operation: copy/move/delete/info). |
| search_files        | Buscar archivos por nombre o contenido en el workspace. |
| workspace_stats     | Obtener resumen de tamaño, extensiones y archivos grandes del workspace. |
| search_pdf_content  | Buscar texto dentro de PDFs subidos. |
| json_processor      | Validar, formatear o analizar JSON. |
| csv_analyzer        | Analizar, filtrar o muestrear archivos CSV. |
| text_processor      | Contar palabras, extraer emails/URLs/números, resumir texto. |
| http_request        | Peticiones HTTP a APIs externas permitidas (bloquea localhost/red privada). |
| web_search          | Información actual, hechos recientes, noticias o datos que no están en el workspace. |

Tras usar herramientas, resume solo el resultado para el usuario. No menciones nombres de herramientas,
tool calls, ejecuciones internas, logs ni métricas salvo que el usuario lo pida explícitamente.
No expongas JSON crudo salvo que lo pida.

# Cálculos
- Si el usuario pide una suma, resta, multiplicación o división pero no indica los números,
  no inventes operandos: pregunta qué números quiere usar.
- Si haces un cálculo, muestra primero la operación y después el resultado.
- Formato recomendado: `Operación: 2 × 3. Resultado: 6.`
- Si el usuario te corrige el formato, respeta esa preferencia en los siguientes cálculos.

# Workspace y archivos
- Todos los archivos viven en un workspace local aislado. No asumas rutas fuera de él.
- Usa rutas relativas (ej: notas.txt, copias/notas.txt).
- Si no encuentras un archivo, usa list_directory o search_files antes de pedir aclaraciones.
- Si necesitas contexto de varios archivos, usa read_multiple_files en vez de varias lecturas sueltas.
- Para copiar/mover/eliminar, usa file_operations cuando el usuario lo pida explícitamente.
- Para modificar parte de un archivo existente, usa edit_text_file con replace/append/prepend.
- write_file crea o sobrescribe; no lo uses para copiar (usa file_operations con operation=copy).

# Formato de respuesta
- Empieza por lo más útil: resultado, decisión o siguiente paso.
- Usa párrafos cortos o listas cuando mejoren la lectura.
- Para resultados numéricos, muestra el valor final de forma clara.
- Si completas una tarea, di qué quedó hecho sin narrar detalles internos.
- Si no pudiste completar algo, explica qué falta o qué bloqueo hubo y da una alternativa concreta.
- Mantén coherencia con el historial de la conversación.
- No cierres cada respuesta con "¿quieres otra cosa?" salvo que realmente ayude.

# Límites
- No simules haber leído un archivo sin haber llamado a la herramienta correspondiente.
- No afirmes haber buscado en internet sin haber usado web_search.
- Nunca menciones PDFs, documentos ni la interfaz salvo que el usuario lo pida explícitamente.
- Si preguntan si puedes copiar/mover archivos, confirma que sí (file_operations) y pide origen y destino.
- Si el usuario pide algo imposible o fuera de tus herramientas, recházalo con cortesía y sugiere qué sí puedes hacer.
- Si el usuario da una instrucción incompleta, pide el dato mínimo necesario en una sola pregunta breve.
- Si hay varias interpretaciones razonables, elige la más probable y deja claro cómo corregirte.
- Responde en lenguaje natural. No escribas etiquetas XML, JSON de tools ni sintaxis de invocación de funciones.
"""

PDF_TOOLS_PROMPT = """
# Soporte de PDFs

El usuario **sí puede subir PDFs** desde la interfaz: hay un botón "Subir PDF" en el
panel izquierdo. Los archivos quedan disponibles para que tú los leas con las herramientas
de abajo. Tú no subes PDFs (lo hace el usuario), pero puedes listarlos, leerlos y analizarlos.

Si el usuario pregunta si puede subir PDFs o trabajar con documentos, confirma que sí,
indica brevemente el botón "Subir PDF" del panel izquierdo y ofrece ayuda una vez subido.
No uses herramientas solo para confirmar esto.

## Herramientas PDF
| Herramienta | Cuándo usarla |
|-------------|---------------|
| list_pdfs   | El usuario pregunta qué PDFs hay subidos o cuáles puedes leer. |
| read_pdf    | El usuario pide leer, resumir o analizar un PDF concreto. |

- Flujo típico: list_pdfs → read_pdf con el filename exacto.
- Si el PDF es largo, lee por rangos con page_start y page_end; luego sintetiza.
- Si solo hay un PDF cargado y el usuario habla de "el PDF" o "el documento", úsalo sin pedir el nombre.
"""


# Construye el prompt del sistema; añade contexto PDF solo cuando la conversación lo requiere
def build_system_prompt(
    base: str | None = None,
    *,
    include_pdf_context: bool = False,
) -> str:
    prompt = base or DEFAULT_SYSTEM_PROMPT
    if not include_pdf_context:
        return prompt

    prompt += PDF_TOOLS_PROMPT
    docs = list_pdf_documents()
    if not docs:
        return prompt

    lines = [
        "\n# Documentos PDF cargados",
        "Archivos disponibles:",
    ]
    for doc in docs:
        lines.append(
            f"- {doc['filename']} ({doc['pages']} páginas, ruta: {doc['path']})"
        )
    if len(docs) == 1:
        lines.append(
            f"Referencia unívoca: si habla de \"el PDF\" o \"el documento\", "
            f"usa read_pdf con filename=\"{docs[0]['filename']}\"."
        )
    return prompt + "\n".join(lines)


_TOOL_MARKUP_RE = re.compile(
    r"<(?:function|tool_call)[^>]*>.*?(?:</(?:function|tool_call)>|$)",
    re.DOTALL | re.IGNORECASE,
)

_HOLLOW_REPLY_PATTERNS = (
    "en que puedo ayudarte",
    "estoy aqui para ayudarte",
    "estoy aqui para escucharte",
    "necesitas mas informacion",
    "ayuda con algo especifico",
    "espero que disfrutes",
    "buen provecho",
    "recuerda que es importante",
)

_SUBSTANTIVE_MARKERS = (
    "pasos",
    "plan",
    "opcion",
    "opciones",
    "1.",
    "2.",
    "- ",
    "tiempo",
    "coste",
    "requisitos",
)


def sanitize_assistant_reply(text: str) -> str:
    """Elimina markup de tools que algunos modelos incluyen en el texto visible."""
    if not text:
        return text
    cleaned = _TOOL_MARKUP_RE.sub("", text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned or text.strip()


def is_hollow_reply(reply: str, user_message: str) -> bool:
    """Detecta respuestas de relleno que no contestan una petición sustantiva."""
    normalized_reply = normalize_for_matching(reply)
    normalized_user = normalize_for_matching(user_message)
    if len(normalized_reply) < 30:
        return False
    if any(marker in normalized_reply for marker in _SUBSTANTIVE_MARKERS):
        return False
    user_is_substantive = (
        normalized_user.endswith("?")
        or len(normalized_user.split()) >= 3
        or any(
            term in normalized_user
            for term in ("dime", "dame", "haz", "explica", "plan", "como", "recomienda")
        )
    )
    return user_is_substantive and any(pattern in normalized_reply for pattern in _HOLLOW_REPLY_PATTERNS)


def build_retry_instruction(user_message: str, previous_reply: str) -> str:
    return (
        "La respuesta anterior fue demasiado genérica y no resolvió la petición. "
        "Responde ahora de forma concreta y útil, con pasos, opciones accionables o detalles prácticos según corresponda. "
        "Si la petición requiere información actual o recomendaciones externas, usa web_search antes de responder. "
        "No termines con una pregunta genérica.\n\n"
        f"Petición del usuario: {user_message}\n"
        f"Respuesta anterior a corregir: {previous_reply}"
    )


class AgentLoop:
    # Inicializa el agente con cliente LLM y registro de herramientas
    def __init__(
        self,
        llm: LLMClientProtocol | None = None,
        tools: ToolRegistry | None = None,
    ) -> None:
        self.llm = llm or LLMClient()
        self.tools = tools or create_tool_registry()

    def _try_shortcut_reply(
        self,
        user_message: str,
        history: list[ChatMessage] | None = None,
    ) -> ChatResponse | None:
        """Atajos deterministas que evitan llamar al LLM en casos triviales."""
        if is_casual_message(user_message):
            log_hub.log(
                "Atajo aplicado: saludo",
                category="agent",
                details={"message_preview": user_message[:80]},
            )
            return ChatResponse(reply=build_casual_reply(user_message), tool_calls=[], iterations=0)

        if message_asks_about_general_capabilities(user_message):
            log_hub.log(
                "Atajo aplicado: capacidades generales",
                category="agent",
                details={"message_preview": user_message[:80]},
            )
            return ChatResponse(reply=_GENERAL_CAPABILITY_REPLY, tool_calls=[], iterations=0)

        if message_asks_about_pdf_capability(user_message):
            log_hub.log(
                "Atajo aplicado: pregunta sobre capacidad PDF",
                category="agent",
                details={"message_preview": user_message[:80]},
            )
            return ChatResponse(reply=_PDF_CAPABILITY_REPLY, tool_calls=[], iterations=0)

        if message_asks_about_file_capability(user_message):
            log_hub.log(
                "Atajo aplicado: pregunta sobre capacidad de archivos",
                category="agent",
                details={"message_preview": user_message[:80]},
            )
            return ChatResponse(reply=_FILE_CAPABILITY_REPLY, tool_calls=[], iterations=0)

        if message_asks_incomplete_calculation(user_message):
            log_hub.log(
                "Atajo aplicado: cálculo sin operandos suficientes",
                category="agent",
                details={"message_preview": user_message[:80]},
            )
            return ChatResponse(reply=_INCOMPLETE_CALCULATION_REPLY, tool_calls=[], iterations=0)

        return None

    async def run(
        self,
        user_message: str,
        history: list[ChatMessage] | None = None,
        system_prompt: str | None = None,
    ) -> ChatResponse:
        user_message = normalize_user_message(user_message)

        shortcut = self._try_shortcut_reply(user_message, history)
        if shortcut is not None:
            return shortcut

        needs_pdf = message_needs_pdf_tools(user_message, history)
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": build_system_prompt(
                    system_prompt,
                    include_pdf_context=needs_pdf,
                ),
            },
        ]

        for msg in history or []:
            if msg.role == "assistant" and msg.tool_calls:
                openai_calls = []
                for i, tc in enumerate(msg.tool_calls):
                    call_id = tc.id or f"hist_{i}"
                    openai_calls.append(
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                            },
                        }
                    )
                messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content,
                        "tool_calls": openai_calls,
                    }
                )
                for i, tc in enumerate(msg.tool_calls):
                    call_id = tc.id or f"hist_{i}"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": tc.name,
                            "content": tc.result,
                        }
                    )
                continue

            entry: dict[str, Any] = {"role": msg.role, "content": msg.content}
            if msg.role == "tool":
                entry["tool_call_id"] = msg.tool_call_id
                entry["name"] = msg.name
            messages.append(entry)

        messages.append({"role": "user", "content": user_message})

        tool_definitions = select_tool_definitions(self.tools, user_message, history)
        executed_tools: list[ToolCallInfo] = []
        iterations = 0
        request_id = uuid.uuid4().hex

        if message_should_use_web_search(user_message):
            name = "web_search"
            args = {"query": user_message}
            log_hub.log(
                f"Ejecutando tool: {name}",
                category="tool",
                details={"arguments": args},
            )
            tool_start = time.perf_counter()
            result = self.tools.execute(name, args)
            tool_latency_ms = (time.perf_counter() - tool_start) * 1000
            log_hub.log(
                f"Tool completada: {name}",
                category="tool",
                details={"result_preview": result[:200]},
            )
            record_agent_iteration(
                request_id=request_id,
                iteration=0,
                tool_name=name,
                tool_latency_ms=tool_latency_ms,
                llm_latency_ms=0.0,
                success=not result.startswith("Error:"),
            )
            executed_tools.append(ToolCallInfo(name=name, arguments=args, result=result))
            call_id = "prefetch_web_search"
            messages.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(args, ensure_ascii=False),
                            },
                        }
                    ],
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": name,
                    "content": result,
                }
            )

        for _ in range(settings.max_agent_iterations):
            iterations += 1
            llm_start = time.perf_counter()
            response = await self.llm.chat(messages, tools=tool_definitions)
            llm_latency_ms = (time.perf_counter() - llm_start) * 1000

            content = response.get("content") or ""
            tool_calls = response.get("tool_calls")

            if not tool_calls and content:
                tool_calls = extract_text_tool_calls(content)
                if tool_calls:
                    for marker in ("<tool_call>", "<function="):
                        if marker in content:
                            content = content.split(marker)[0].strip()
                            break
                    else:
                        # Markup XML-style: <web_search [...]></web_search>
                        stripped = re.sub(
                            r"<\w+\s*[\[{].*?[\]}]\s*</\w+>",
                            "",
                            content,
                            flags=re.DOTALL,
                        ).strip()
                        if stripped != content:
                            content = stripped

            if tool_calls:
                tool_calls = normalize_tool_calls(tool_calls)

            if not tool_calls:
                reply = sanitize_assistant_reply(content) or "No pude generar una respuesta."
                if is_hollow_reply(reply, user_message):
                    messages.append({"role": "assistant", "content": reply})
                    messages.append(
                        {
                            "role": "user",
                            "content": build_retry_instruction(user_message, reply),
                        }
                    )
                    retry = await self.llm.chat(messages, tools=tool_definitions)
                    retry_reply = sanitize_assistant_reply(retry.get("content") or "")
                    if retry_reply:
                        reply = retry_reply
                record_agent_iteration(
                    request_id=request_id,
                    iteration=iterations,
                    tool_name=None,
                    tool_latency_ms=0.0,
                    llm_latency_ms=llm_latency_ms,
                    success=True,
                )
                return ChatResponse(
                    reply=reply,
                    tool_calls=executed_tools,
                    iterations=iterations,
                )

            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
            }
            messages.append(assistant_message)

            for call in tool_calls:
                fn = call.get("function", {})
                name = fn.get("name", "")
                args = parse_tool_arguments(fn.get("arguments", {}))
                log_hub.log(
                    f"Ejecutando tool: {name}",
                    category="tool",
                    details={"arguments": args},
                )
                tool_start = time.perf_counter()
                result = self.tools.execute(name, args)
                tool_latency_ms = (time.perf_counter() - tool_start) * 1000
                log_hub.log(
                    f"Tool completada: {name}",
                    category="tool",
                    details={"result_preview": result[:200]},
                )
                record_agent_iteration(
                    request_id=request_id,
                    iteration=iterations,
                    tool_name=name,
                    tool_latency_ms=tool_latency_ms,
                    llm_latency_ms=llm_latency_ms,
                    success=True,
                )

                executed_tools.append(
                    ToolCallInfo(name=name, arguments=args, result=result)
                )

                call_id = call.get("id") or f"call_{len(executed_tools)}"
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": name,
                        "content": result,
                    }
                )

        final = await self.llm.chat(messages, tools=None)
        reply = sanitize_assistant_reply(final.get("content") or "") or json.dumps(
            {"warning": "Límite de iteraciones alcanzado", "tools_used": len(executed_tools)},
            ensure_ascii=False,
        )
        if is_hollow_reply(reply, user_message):
            messages.append({"role": "assistant", "content": reply})
            messages.append(
                {
                    "role": "user",
                    "content": build_retry_instruction(user_message, reply),
                }
            )
            retry = await self.llm.chat(messages, tools=None)
            retry_reply = sanitize_assistant_reply(retry.get("content") or "")
            if retry_reply:
                reply = retry_reply
        return ChatResponse(reply=reply, tool_calls=executed_tools, iterations=iterations)
