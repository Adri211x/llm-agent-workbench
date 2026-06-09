"""
Matriz exhaustiva de entradas para todas las tools.
Garantiza que ninguna combinación lanza excepción sin capturar (siempre devuelve str).
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.agent.tools.registry import create_tool_registry

# --- calculator ---

CALCULATOR_CASES = [
    pytest.param({"expression": "2 + 2"}, "4", id="suma"),
    pytest.param({"expression": "sqrt(16)"}, "4", id="sqrt"),
    pytest.param({"expression": "15/100 * 840"}, "126", id="porcentaje"),
    pytest.param({"expression": "2 ** 10"}, "1024", id="potencia"),
    pytest.param({"expression": "-5 + 3"}, "-2", id="negativos"),
    pytest.param({"expression": "pi * 2"}, None, id="pi"),  # resultado numérico
    pytest.param({}, None, id="vacio", marks=pytest.mark.expect_error),
    pytest.param({"expression": ""}, None, id="expresion_vacia", marks=pytest.mark.expect_error),
    pytest.param({"expression": "   "}, None, id="solo_espacios", marks=pytest.mark.expect_error),
    pytest.param({"expression": "__import__('os')"}, None, id="inyeccion", marks=pytest.mark.expect_error),
    pytest.param({"expression": "eval('1')"}, None, id="eval", marks=pytest.mark.expect_error),
    pytest.param({"expression": "1/0"}, None, id="division_cero", marks=pytest.mark.expect_error),
    pytest.param({"expression": "abc + 1"}, None, id="syntax_error", marks=pytest.mark.expect_error),
    pytest.param({"expression": "open('/etc/passwd')"}, None, id="funcion_prohibida", marks=pytest.mark.expect_error),
]

# --- get_datetime ---

DATETIME_CASES = [
    pytest.param({}, id="sin_args"),
    pytest.param({"timezone": "UTC"}, id="utc"),
    pytest.param({"timezone": "Europe/Madrid"}, id="madrid"),
    pytest.param({"timezone": ""}, id="vacio"),
    pytest.param({"timezone": 123}, id="numero", marks=pytest.mark.expect_error),
    pytest.param({"timezone": "🌍"}, id="emoji", marks=pytest.mark.expect_error),
]

# --- read_file / write_file / list_directory ---

FILE_PATH_CASES = [
    pytest.param({"path": "README.txt"}, id="readme"),
    pytest.param({"path": ""}, id="vacio", marks=pytest.mark.expect_error),
    pytest.param({"path": "   "}, id="espacios", marks=pytest.mark.expect_error),
    pytest.param({"path": "no/existe/archivo.txt"}, id="no_existe", marks=pytest.mark.expect_error),
    pytest.param({"path": "../../etc/passwd"}, id="traversal", marks=pytest.mark.expect_error),
    pytest.param({"path": "..\\..\\windows\\system32"}, id="traversal_win", marks=pytest.mark.expect_error),
    pytest.param({}, id="sin_path", marks=pytest.mark.expect_error),
]

WRITE_FILE_CASES = [
    pytest.param({"path": "matrix_test.txt", "content": "hola"}, id="ok"),
    pytest.param({"path": "subdir/nested.txt", "content": "anidado"}, id="subdir"),
    pytest.param({"path": "empty.txt", "content": ""}, id="contenido_vacio"),
    pytest.param({"path": "unicode.txt", "content": "añáéíóú 🚀"}, id="unicode"),
    pytest.param({"path": "", "content": "x"}, id="path_vacio", marks=pytest.mark.expect_error),
    pytest.param({"path": "x.txt"}, id="sin_content"),  # content default ""
    pytest.param({"path": "../../hack.txt", "content": "bad"}, id="traversal", marks=pytest.mark.expect_error),
]

LIST_DIR_CASES = [
    pytest.param({"path": "."}, id="root"),
    pytest.param({"path": "pdfs"}, id="pdfs"),
    pytest.param({"path": ""}, id="vacio_default"),
    pytest.param({"path": "   "}, id="espacios_default"),
    pytest.param({}, id="sin_path"),
    pytest.param({"path": "no_existe_dir"}, id="no_existe", marks=pytest.mark.expect_error),
    pytest.param({"path": "README.txt"}, id="es_archivo", marks=pytest.mark.expect_error),
    pytest.param({"path": "../../"}, id="traversal", marks=pytest.mark.expect_error),
]

# --- read_pdf ---

READ_PDF_CASES = [
    pytest.param({"filename": "no.pdf"}, id="no_existe", marks=pytest.mark.expect_error),
    pytest.param({"filename": ""}, id="vacio", marks=pytest.mark.expect_error),
    pytest.param({"filename": "   "}, id="espacios", marks=pytest.mark.expect_error),
    pytest.param({"filename": "pdfs/no.pdf"}, id="ruta_pdfs", marks=pytest.mark.expect_error),
    pytest.param({"filename": "../../secret.pdf"}, id="traversal", marks=pytest.mark.expect_error),
    pytest.param({}, id="sin_filename", marks=pytest.mark.expect_error),
    pytest.param({"filename": "x.pdf", "page_start": "abc"}, id="page_start_invalido", marks=pytest.mark.expect_error),
    pytest.param({"filename": "x.pdf", "page_start": -1}, id="page_start_negativo", marks=pytest.mark.expect_error),
]

# --- web_search ---

WEB_SEARCH_CASES = [
    pytest.param({"query": "consulta general"}, id="normal"),
    pytest.param({"query": "consulta breve"}, id="breve"),
    pytest.param({"query": "¿Qué es la IA?"}, id="unicode"),
    pytest.param({"query": "a" * 500}, id="query_larga"),
    pytest.param({"query": ""}, id="vacio", marks=pytest.mark.expect_error),
    pytest.param({"query": "   "}, id="espacios", marks=pytest.mark.expect_error),
    pytest.param({}, id="sin_query", marks=pytest.mark.expect_error),
]

# --- Groq formats (tool name + must contain in args JSON) ---

GROQ_FORMAT_CASES = [
    ('<function=web_search>{"query": "consulta general"}</function>', "web_search", "consulta general"),
    ('<function=calculator({"expression": "13/100 * 4878.23"})</function>', "calculator", "13/100"),
    ('<function=calculator {"expression": "126 + 1175.1"} </function>', "calculator", "126"),
    ('<function=read_pdf,{"filename":"pdfs/doc.pdf"}</function>', "read_pdf", "doc.pdf"),
    ('<function=list_directory[]{"path":"pdfs/"}</function>', "list_directory", "pdfs"),
    ('<function=list_directory</function [{"path": "pdfs/"}]>', "list_directory", "pdfs"),
    ('<function=web_search={"query": "consulta breve"}></function>', "web_search", "consulta breve"),
    (
        '<function=web_search [{"query": "consulta unicode \\u00e1", '
        '"params": {"date": ""}}](https://example.com/resultado) </function>',
        "web_search",
        "consulta unicode",
    ),
    ('<function=get_datetime>{}</function>', "get_datetime", ""),
    ('<tool_call>{"name": "calculator", "arguments": {"expression": "2+2"}}</tool_call>', "calculator", "2+2"),
    ('<function=write_file {"path": "a.txt", "content": "hi"} </function>', "write_file", "a.txt"),
]


@pytest.fixture
def registry(workspace_tmp):
    return create_tool_registry()


@pytest.fixture
def mock_web_ok(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5):
            return [
                {"title": "Resultado de prueba", "body": "Resumen de prueba"},
                {"title": "Relacionado", "body": "Texto relacionado"},
            ]

    monkeypatch.setattr("ddgs.DDGS", FakeDDGS)


@pytest.fixture
def mock_web_fail(monkeypatch):
    class FakeDDGS:
        def text(self, query, max_results=5):
            raise OSError("sin red")

    monkeypatch.setattr("ddgs.DDGS", FakeDDGS)


def _assert_returns_string(result: str, expect_error: bool) -> None:
    assert isinstance(result, str)
    assert len(result) > 0
    if expect_error:
        assert "Error" in result or "error" in result.lower() or "No se encontraron" in result


def _has_mark(request: pytest.FixtureRequest, mark_name: str) -> bool:
    return mark_name in request.node.keywords


@pytest.mark.parametrize("args,expected", CALCULATOR_CASES)
def test_calculator_matrix(registry, request, args, expected):
    result = registry.execute("calculator", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))
    if expected is not None and "expect_error" not in request.node.keywords:
        assert result == expected or result.replace(".", "").isdigit() or result.lstrip("-").replace(".", "").isdigit()


@pytest.mark.parametrize("args", DATETIME_CASES)
def test_get_datetime_matrix(registry, request, args):
    result = registry.execute("get_datetime", args)
    expect_error = _has_mark(request, "expect_error")
    _assert_returns_string(result, expect_error)
    if not expect_error:
        data = json.loads(result)
        assert "datetime_utc" in data
        assert "timestamp" in data


@pytest.mark.parametrize("args", FILE_PATH_CASES)
def test_read_file_matrix(registry, request, args):
    result = registry.execute("read_file", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))


@pytest.mark.parametrize("args", WRITE_FILE_CASES)
def test_write_file_matrix(registry, request, args):
    result = registry.execute("write_file", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))
    if "expect_error" not in request.node.keywords and args.get("path") and not args["path"].startswith(".."):
        if "escrito correctamente" in result:
            read_back = registry.execute("read_file", {"path": args["path"]})
            assert "Error" not in read_back or "no existe" not in read_back


@pytest.mark.parametrize("args", LIST_DIR_CASES)
def test_list_directory_matrix(registry, request, args):
    result = registry.execute("list_directory", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))


@pytest.mark.parametrize("args", READ_PDF_CASES)
def test_read_pdf_matrix(registry, request, args):
    result = registry.execute("read_pdf", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))


@pytest.mark.parametrize("args", WEB_SEARCH_CASES)
def test_web_search_matrix(registry, request, mock_web_ok, args):
    result = registry.execute("web_search", args)
    _assert_returns_string(result, _has_mark(request, "expect_error"))
    if "expect_error" not in request.node.keywords:
        assert "Resultado" in result or "Consulta" in result


def test_web_search_network_error(registry, mock_web_fail):
    result = registry.execute("web_search", {"query": "test"})
    assert "Error en búsqueda web" in result


@pytest.mark.parametrize("tool_name", [
    "calculator", "get_datetime", "read_file", "write_file",
    "list_directory", "read_pdf", "web_search", "tool_inexistente",
])
def test_unknown_or_empty_args_never_crash(registry, mock_web_ok, tool_name):
    for args in [{}, {"": ""}, {"unexpected": "value"}]:
        result = registry.execute(tool_name, args)
        assert isinstance(result, str)
        assert len(result) > 0


@pytest.mark.parametrize("text,expected_tool,arg_fragment", GROQ_FORMAT_CASES)
def test_groq_format_matrix(text, expected_tool, arg_fragment):
    from app.llm.client import extract_text_tool_calls, _recover_groq_tool_use_failure

    calls = extract_text_tool_calls(text)
    assert calls is not None, f"No parseado: {text}"
    assert calls[0]["function"]["name"] == expected_tool
    if arg_fragment:
        assert arg_fragment in calls[0]["function"]["arguments"]

    class FakeError:
        body = {"error": {"code": "tool_use_failed", "failed_generation": text}}

    recovered = _recover_groq_tool_use_failure(FakeError())  # type: ignore[arg-type]
    assert recovered is not None
    assert recovered["tool_calls"][0]["function"]["name"] == expected_tool


def test_agent_executes_all_tools_without_crash(registry, mock_web_ok, workspace_tmp):
    import asyncio
    from app.agent.loop import AgentLoop

    tool_calls_sequence = [
        ("calculator", {"expression": "1+1"}),
        ("get_datetime", {}),
        ("write_file", {"path": "agent_test.txt", "content": "ok"}),
        ("read_file", {"path": "agent_test.txt"}),
        ("list_directory", {"path": "."}),
        ("read_pdf", {"filename": "missing.pdf"}),
        ("web_search", {"query": "test"}),
    ]

    class SequentialLLM:
        def __init__(self):
            self.step = 0

        async def chat(self, messages, tools=None):
            if self.step < len(tool_calls_sequence):
                name, args = tool_calls_sequence[self.step]
                self.step += 1
                return {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": f"c{self.step}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }],
                }
            return {"role": "assistant", "content": "Completado.", "tool_calls": None}

        async def is_reachable(self):
            return True

    agent = AgentLoop(llm=SequentialLLM(), tools=registry)
    result = asyncio.run(agent.run("prueba exhaustiva"))
    assert result.reply == "Completado."
    assert len(result.tool_calls) == len(tool_calls_sequence)
