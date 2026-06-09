"""Tests del cliente LLM: parsers de tool calls, recuperación Groq y manejo de errores."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.llm.client import (
    APIConnectionError,
    BadRequestError,
    LLMClient,
    LLMConnectionException,
    LLMException,
    LLMTimeoutException,
    _recover_groq_tool_use_failure,
    extract_text_tool_calls,
    normalize_base_url,
    normalize_tool_calls,
    parse_tool_arguments,
)


def _http_response(status: int = 400) -> httpx.Response:
    request = httpx.Request("GET", "https://example.com")
    return httpx.Response(status, request=request, headers={}, content=b"")


def _groq_error(failed_generation: str) -> BadRequestError:
    return BadRequestError(
        "groq",
        response=_http_response(),
        body={"error": {"code": "tool_use_failed", "failed_generation": failed_generation}},
    )


# --- parse_tool_arguments ---


def test_parse_tool_arguments_dict_and_json():
    assert parse_tool_arguments('{"a": 1}') == {"a": 1}
    assert parse_tool_arguments({"b": 2}) == {"b": 2}
    assert parse_tool_arguments("texto") == {"input": "texto"}


def test_parse_tool_arguments_always_returns_dict():
    assert parse_tool_arguments(None) == {}
    assert parse_tool_arguments("null") == {}
    assert parse_tool_arguments("") == {}
    assert parse_tool_arguments("   ") == {}
    assert parse_tool_arguments("123") == {}
    assert parse_tool_arguments("true") == {}
    assert parse_tool_arguments('[{"a": 1}]') == {"a": 1}
    assert parse_tool_arguments(42) == {}


# --- normalize helpers ---


def test_normalize_tool_calls_adds_type_and_serializes_args():
    calls = normalize_tool_calls(
        [{"id": "1", "function": {"name": "calculator", "arguments": {"expression": "1+1"}}}]
    )
    assert calls[0]["type"] == "function"
    assert isinstance(calls[0]["function"]["arguments"], str)


def test_normalize_base_url_appends_v1_when_missing():
    assert normalize_base_url("http://localhost:11434") == "http://localhost:11434/v1"
    assert normalize_base_url("http://localhost:11434/") == "http://localhost:11434/v1"
    assert normalize_base_url("https://api.openai.com/v1") == "https://api.openai.com/v1"
    assert normalize_base_url("https://api.groq.com/openai") == "https://api.groq.com/openai/v1"


# --- extract_text_tool_calls: formatos exóticos de Groq y XML ---


@pytest.mark.parametrize(
    "text,expected_name,needle",
    [
        ('<function=web_search>{"query": "consulta general"}</function>', "web_search", '"query"'),
        (
            '<web_search [{"query": "consulta con parametros", '
            '"params": {"lang": "es"}}]</web_search>',
            "web_search",
            "parametros",
        ),
        (
            '<tool_call>{"name": "calculator", "arguments": {"expression": "2+2"}}</tool_call>',
            "calculator",
            "2+2",
        ),
        ('<function=calculator({"expression": "13/100 * 4878.23"})</function>', "calculator", "13/100"),
        ('<function=calculator {"expression": "126 + 1175.1"} </function>', "calculator", "126 + 1175.1"),
        ('<function=read_pdf,{"filename":"pdfs/foo.pdf"}</function>', "read_pdf", "foo.pdf"),
        ('<function=list_directory[]{"path":"pdfs/"}</function>', "list_directory", "pdfs/"),
        ('<function=list_directory</function [{"path": "pdfs/"}]>', "list_directory", "pdfs/"),
        ('<function=web_search={"query": "consulta simple"}></function>', "web_search", "consulta simple"),
        (
            '<function=web_search "{\\"query\\": \\"consulta escapada web\\"}</function>',
            "web_search",
            "consulta escapada",
        ),
        (
            '<function=web_search [{"query": "consulta unicode \\u00e1", '
            '"params": {"date": ""}}](https://example.com/resultado) </function>',
            "web_search",
            "consulta unicode",
        ),
    ],
)
def test_extract_text_tool_calls_parses_formats(text, expected_name, needle):
    calls = extract_text_tool_calls(text)
    assert calls is not None
    assert calls[0]["function"]["name"] == expected_name
    assert needle in calls[0]["function"]["arguments"]


def test_extract_text_tool_calls_ignores_invalid_tool_call():
    assert extract_text_tool_calls("<tool_call>{invalido}</tool_call>") is None


# --- _recover_groq_tool_use_failure ---


@pytest.mark.parametrize(
    "failed_generation,expected_name",
    [
        ('<function=list_directory[]{"path":"pdfs/"}</function>', "list_directory"),
        ('<function=list_directory</function [{"path": "pdfs/"}]>', "list_directory"),
        ('<function=web_search={"query": "consulta simple"}></function>', "web_search"),
        ('<function=web_search "{\\"query\\": \\"consulta escapada web\\"}</function>', "web_search"),
        (
            '<function=web_search [{"query": "consulta unicode \\u00e1", '
            '"params": {"date": ""}}](https://example.com/resultado) </function>',
            "web_search",
        ),
        ('<function=read_pdf,{"filename":"pdfs/foo.pdf"}</function>', "read_pdf"),
        ('<function=calculator {"expression": "126 + 1175.1"} </function>', "calculator"),
    ],
)
def test_recover_groq_tool_use_failure_recovers(failed_generation, expected_name):
    recovered = _recover_groq_tool_use_failure(_groq_error(failed_generation))
    assert recovered is not None
    assert recovered["tool_calls"][0]["function"]["name"] == expected_name


def test_recover_groq_returns_none_for_unknown_error():
    err = BadRequestError("msg", response=_http_response(), body={"error": {"code": "otro_error"}})
    assert _recover_groq_tool_use_failure(err) is None


def test_recover_groq_returns_none_for_non_dict_body():
    err = BadRequestError("msg", response=_http_response(), body="no-json")
    assert _recover_groq_tool_use_failure(err) is None


# --- LLMClient.is_reachable / chat ---


def test_is_reachable_returns_false_on_timeout(monkeypatch):
    client = LLMClient()
    monkeypatch.setattr("app.llm.client.settings.llm_health_timeout", 1)

    async def boom():
        raise asyncio.TimeoutError("timeout")

    monkeypatch.setattr(client.client.models, "list", AsyncMock(side_effect=boom))
    assert asyncio.run(client.is_reachable()) is False


def test_is_reachable_returns_false_on_connection_error(monkeypatch):
    client = LLMClient()

    async def boom():
        raise APIConnectionError(
            message="conexión imposible",
            request=httpx.Request("GET", "https://example.com"),
        )

    monkeypatch.setattr(client.client.models, "list", AsyncMock(side_effect=boom))
    assert asyncio.run(client.is_reachable()) is False


def test_chat_returns_tool_calls(monkeypatch):
    client = LLMClient()

    fake_message = SimpleNamespace(
        role=None,
        content="texto",
        tool_calls=[
            SimpleNamespace(
                id="call_1",
                function=SimpleNamespace(name="calculator", arguments='{"expression": "1+1"}'),
            )
        ],
    )
    fake_response = SimpleNamespace(choices=[SimpleNamespace(message=fake_message)])

    async def fake_create(**kwargs):
        return fake_response

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))
    result = asyncio.run(
        client.chat([{"role": "user", "content": "hola"}], tools=[{"name": "calculator"}])
    )

    assert result["role"] == "assistant"
    assert result["content"] == "texto"
    assert result["tool_calls"][0]["function"]["name"] == "calculator"


def test_chat_raises_timeout_after_retries(monkeypatch):
    client = LLMClient()
    client.max_retries = 2

    async def fake_create(**kwargs):
        raise asyncio.TimeoutError("timeout")

    async def fake_sleep(_):
        return None

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))
    monkeypatch.setattr("app.llm.client.asyncio.sleep", fake_sleep)

    with pytest.raises(LLMTimeoutException):
        asyncio.run(client.chat([{"role": "user", "content": "hola"}]))


def test_chat_raises_connection_error_after_retries(monkeypatch):
    client = LLMClient()
    client.max_retries = 2

    async def fake_create(**kwargs):
        raise APIConnectionError(
            message="fallo de conexión",
            request=httpx.Request("GET", "https://example.com"),
        )

    async def fake_sleep(_):
        return None

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))
    monkeypatch.setattr("app.llm.client.asyncio.sleep", fake_sleep)

    with pytest.raises(LLMConnectionException):
        asyncio.run(client.chat([{"role": "user", "content": "hola"}]))


def test_chat_recovers_groq_tool_call(monkeypatch):
    client = LLMClient()
    error = _groq_error('<function=calculator {"expression": "2+2"}></function>')

    async def fake_create(**kwargs):
        raise error

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))
    result = asyncio.run(
        client.chat([{"role": "user", "content": "hola"}], tools=[{"name": "calculator"}])
    )
    assert result["tool_calls"][0]["function"]["name"] == "calculator"


def test_chat_bad_request_not_recovered_raises(monkeypatch):
    client = LLMClient()
    error = BadRequestError(
        "error de solicitud",
        response=_http_response(),
        body={"error": {"code": "otro_error"}},
    )

    async def fake_create(**kwargs):
        raise error

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))

    with pytest.raises(LLMException):
        asyncio.run(
            client.chat([{"role": "user", "content": "hola"}], tools=[{"name": "calculator"}])
        )


def test_chat_raises_generic_llm_exception(monkeypatch):
    client = LLMClient()

    async def fake_create(**kwargs):
        raise RuntimeError("error inesperado")

    monkeypatch.setattr(client.client.chat.completions, "create", AsyncMock(side_effect=fake_create))

    with pytest.raises(LLMException):
        asyncio.run(
            client.chat([{"role": "user", "content": "hola"}], tools=[{"name": "calculator"}])
        )
