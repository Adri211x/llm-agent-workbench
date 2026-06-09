"""Tests del bucle del agente con LLM simulado."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.agent.loop import (
    AgentLoop,
    build_casual_reply,
    build_system_prompt,
    is_casual_message,
    is_hollow_reply,
    message_asks_about_pdf_capability,
    message_asks_about_file_capability,
    message_asks_about_general_capabilities,
    message_asks_incomplete_calculation,
    message_needs_pdf_tools,
    message_should_use_web_search,
    sanitize_assistant_reply,
    select_tool_definitions,
)
from app.agent.tools.registry import create_tool_registry


class MockLLM:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses
        self.call_count = 0
        self.messages_history: list[list[dict[str, Any]]] = []
        self.tools_history: list[list[dict[str, Any]] | None] = []

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        self.messages_history.append(messages)
        self.tools_history.append(tools)
        response = self.responses[min(self.call_count, len(self.responses) - 1)]
        self.call_count += 1
        return response

    async def is_reachable(self) -> bool:
        return True


@pytest.mark.parametrize(
    "user_message,expected_fragment",
    [
        ("respuesta directa", "respuesta directa"),
    ],
)
def test_agent_direct_reply(user_message, expected_fragment):
    llm = MockLLM([{"role": "assistant", "content": expected_fragment, "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message=user_message))

    assert expected_fragment in result.reply
    assert result.tool_calls == []
    assert result.iterations == 1
    assert llm.call_count == 1


def test_casual_greeting_short_circuits_llm():
    llm = MockLLM([{"role": "assistant", "content": "should not be used", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message="hola"))

    assert llm.call_count == 0
    assert result.iterations == 0
    assert result.tool_calls == []
    assert "pdf" not in result.reply.lower()
    assert "panel" not in result.reply.lower()
    assert result.reply == build_casual_reply("hola")


def test_casual_message_disables_tools():
    llm = MockLLM([{"role": "assistant", "content": "¡Hola!", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message="gracias"))

    assert llm.call_count == 0
    assert result.reply == build_casual_reply("gracias")


def test_general_capability_question_short_circuits_llm():
    llm = MockLLM([{"content": "respuesta generica", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run("Hola, ¿qué puedes hacer?"))

    assert llm.call_count == 0
    assert result.tool_calls == []
    assert "workspace" in result.reply.lower()
    assert "archivos" in result.reply.lower()
    assert "internet" in result.reply.lower()


def test_message_asks_about_general_capabilities():
    assert message_asks_about_general_capabilities("¿Qué puedes hacer?")
    assert message_asks_about_general_capabilities("¿Qué sabes hacer?")
    assert message_asks_about_general_capabilities("¿Para qué sirves?")
    assert message_asks_about_general_capabilities("Dime tus capacidades")
    assert not message_asks_about_general_capabilities("hola")
    assert not message_asks_about_general_capabilities("puedes ayudarme con este csv")


def test_non_pdf_message_excludes_pdf_tools():
    llm = MockLLM([{"role": "assistant", "content": "Claro.", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    asyncio.run(agent.run(user_message="¿Cuánto es 2+2?"))

    tools = llm.tools_history[0]
    assert tools is not None
    tool_names = {t["function"]["name"] for t in tools}
    assert "list_pdfs" not in tool_names
    assert "read_pdf" not in tool_names
    assert "calculator" in tool_names


def test_pdf_message_includes_pdf_tools():
    llm = MockLLM([{"role": "assistant", "content": "Ok.", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    asyncio.run(agent.run(user_message="Resume el PDF que subí"))

    tools = llm.tools_history[0]
    assert tools is not None
    tool_names = {t["function"]["name"] for t in tools}
    assert "list_pdfs" in tool_names
    assert "read_pdf" in tool_names
    assert "Soporte de PDFs" in llm.messages_history[0][0]["content"]


def test_is_casual_message():
    assert is_casual_message("hola")
    assert is_casual_message("  Hola!  ")
    assert is_casual_message("gracias")
    assert not is_casual_message("hola, resume mi pdf")
    assert not is_casual_message("¿Qué hora es?")


def test_build_casual_reply():
    assert build_casual_reply("hola") == "¡Hola! ¿En qué puedo ayudarte?"
    assert build_casual_reply("hello") == "Hello! How can I help you?"
    assert "De nada" in build_casual_reply("gracias")


def test_message_asks_about_file_capability():
    assert message_asks_about_file_capability("¿Puedes copiar archivos?")
    assert message_asks_about_file_capability("puedo mover archivos?")
    assert not message_asks_about_file_capability("copia notas.txt a backup/notas.txt")
    assert not message_asks_about_file_capability("¿Qué hora es?")


def test_file_capability_question_short_circuits_llm():
    llm = MockLLM([{"content": "no puedo", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())
    result = asyncio.run(agent.run("¿Puedes copiar archivos?"))
    assert llm.call_count == 0
    assert "copiar" in result.reply.lower()


def test_incomplete_calculation_short_circuits_llm():
    llm = MockLLM([{"content": "2 * 3 = 6", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run("Hazme una multiplicación"))

    assert llm.call_count == 0
    assert result.tool_calls == []
    assert "números" in result.reply.lower()
    assert "operación" in result.reply.lower()


def test_message_asks_incomplete_calculation():
    assert message_asks_incomplete_calculation("Hazme una multiplicación")
    assert message_asks_incomplete_calculation("divide entre 4")
    assert not message_asks_incomplete_calculation("multiplica 2 y 3")
    assert not message_asks_incomplete_calculation("2 * 3")


def test_message_should_use_web_search_for_open_recommendations():
    assert message_should_use_web_search("Que puedo hacer hoy")
    assert message_should_use_web_search("Dime cómo puedo preparar un plan")
    assert message_should_use_web_search("Recomiéndame opciones para este fin de semana")
    assert not message_should_use_web_search("Busca en archivos del proyecto")
    assert not message_should_use_web_search("Analiza este CSV")


def test_message_asks_about_pdf_capability():
    assert message_asks_about_pdf_capability("¿puedo subir un pdf?")
    assert message_asks_about_pdf_capability("tambien puedo subir un pdf?")
    assert message_asks_about_pdf_capability("¿Puedes leer PDFs?")
    assert message_asks_about_pdf_capability("¿Aceptas PDF?")
    assert not message_asks_about_pdf_capability("resume el pdf que subí")
    assert not message_asks_about_pdf_capability("lee mi documento")


def test_pdf_capability_question_hides_pdf_tools():
    registry = create_tool_registry()
    tools = select_tool_definitions(registry, "¿puedo subir un pdf?")
    assert tools is not None
    names = {t["function"]["name"] for t in tools}
    assert "list_pdfs" not in names
    assert "read_pdf" not in names


def test_sanitize_assistant_reply_strips_function_markup():
    raw = (
        "Hola. No hay PDFs. "
        "<function=list_pdfs></function> "
        "¿Necesitas algo más?"
    )
    cleaned = sanitize_assistant_reply(raw)
    assert "<function=" not in cleaned
    assert "list_pdfs" not in cleaned
    assert "¿Necesitas algo más?" in cleaned


def test_hollow_reply_detection_is_generic():
    assert is_hollow_reply(
        "Estoy aquí para ayudarte en lo que pueda. ¿Necesitas más información?",
        "Dime cómo puedo organizar un plan",
    )
    assert not is_hollow_reply(
        "Plan: 1. Define objetivo. 2. Elige fecha. 3. Prepara presupuesto.",
        "Dime cómo puedo organizar un plan",
    )


def test_agent_retries_hollow_reply():
    llm = MockLLM(
        [
            {
                "role": "assistant",
                "content": "Estoy aquí para ayudarte en lo que pueda. ¿Necesitas más información?",
                "tool_calls": None,
            },
            {
                "role": "assistant",
                "content": "Plan: 1. Define objetivo. 2. Elige fecha. 3. Prepara presupuesto.",
                "tool_calls": None,
            },
        ]
    )
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run("Dime cómo puedo organizar un plan"))

    assert llm.call_count == 2
    assert "Plan:" in result.reply


def test_message_needs_pdf_tools():
    assert message_needs_pdf_tools("Resume el documento")
    assert message_needs_pdf_tools("¿Qué PDFs tengo?")
    assert not message_needs_pdf_tools("¿Qué hora es?")


def test_agent_executes_calculator_tool():
    llm = MockLLM(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "calculator",
                            "arguments": '{"expression": "2+2"}',
                        },
                    }
                ],
            },
            {"role": "assistant", "content": "El resultado es 4.", "tool_calls": None},
        ]
    )
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message="¿Cuánto es 2+2?"))

    assert result.reply == "El resultado es 4."
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "calculator"
    assert result.tool_calls[0].result == "4"
    assert result.iterations == 2


def test_agent_parses_prompt_tool_calls():
    llm = MockLLM(
        [
            {
                "role": "assistant",
                "content": (
                    'Voy a calcular.\n'
                    '<tool_call>{"name": "calculator", "arguments": {"expression": "3*3"}}</tool_call>'
                ),
                "tool_calls": None,
            },
            {"role": "assistant", "content": "Son 9.", "tool_calls": None},
        ]
    )
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message="3 por 3"))

    assert result.reply == "Son 9."
    assert result.tool_calls[0].result == "9"


def test_agent_parses_xml_style_tool_calls():
    llm = MockLLM(
        [
            {
                "role": "assistant",
                "content": (
                    '<web_search [{"query": "consulta con parametros", '
                    '"params": {"lang": "es"}}]</web_search>'
                ),
                "tool_calls": None,
            },
            {
                "role": "assistant",
                "content": "Respuesta basada en los resultados encontrados.",
                "tool_calls": None,
            },
        ]
    )
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    result = asyncio.run(agent.run(user_message="Busca una consulta con parametros"))

    assert result.tool_calls[0].name == "web_search"
    assert "resultados encontrados" in result.reply


def test_agent_prefetches_web_search_for_open_recommendations(monkeypatch):
    llm = MockLLM(
        [
            {
                "role": "assistant",
                "content": "Te propongo tres opciones accionables basadas en la búsqueda.",
                "tool_calls": None,
            },
        ]
    )
    registry = create_tool_registry()
    monkeypatch.setattr(
        registry,
        "execute",
        lambda name, arguments: "Resultados: opción actual 1, opción actual 2",
    )
    agent = AgentLoop(llm=llm, tools=registry)

    result = asyncio.run(agent.run(user_message="Que puedo hacer hoy"))

    assert result.tool_calls[0].name == "web_search"
    assert result.tool_calls[0].arguments["query"] == "Que puedo hacer hoy"
    messages = llm.messages_history[0]
    assert any(m.get("role") == "tool" and m.get("name") == "web_search" for m in messages)


def test_agent_replays_tool_history():
    from app.models.schemas import ChatMessage, HistoryToolCall

    llm = MockLLM(
        [
            {"role": "assistant", "content": "El resultado es 4.", "tool_calls": None},
        ]
    )
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    asyncio.run(
        agent.run(
            user_message="¿Cuánto era?",
            history=[
                ChatMessage(role="user", content="¿Cuánto es 2+2?"),
                ChatMessage(
                    role="assistant",
                    content="El resultado es 4.",
                    tool_calls=[
                        HistoryToolCall(
                            id="call_prev",
                            name="calculator",
                            arguments={"expression": "2+2"},
                            result="4",
                        )
                    ],
                ),
            ],
        )
    )

    messages = llm.messages_history[0]
    roles = [m["role"] for m in messages]
    assert roles.count("tool") == 1
    assert any(m.get("role") == "assistant" and m.get("tool_calls") for m in messages)
    tool_msg = next(m for m in messages if m["role"] == "tool")
    assert tool_msg["content"] == "4"
    assert tool_msg["name"] == "calculator"


def test_agent_respects_history():
    llm = MockLLM([{"role": "assistant", "content": "Entendido.", "tool_calls": None}])
    agent = AgentLoop(llm=llm, tools=create_tool_registry())

    from app.models.schemas import ChatMessage

    asyncio.run(
        agent.run(
            user_message="continúa",
            history=[
                ChatMessage(role="user", content="antes"),
                ChatMessage(role="assistant", content="ok"),
            ],
        )
    )

    messages = llm.messages_history[0]
    roles = [m["role"] for m in messages]
    assert roles == ["system", "user", "assistant", "user"]
    assert messages[-1]["content"] == "continúa"


def test_system_prompt_lists_available_pdfs(monkeypatch):
    monkeypatch.setattr(
        "app.agent.loop.list_pdf_documents",
        lambda: [
            {
                "filename": "informe.pdf",
                "path": "pdfs/informe.pdf",
                "size_bytes": 1000,
                "pages": 7,
            }
        ],
    )
    prompt = build_system_prompt(include_pdf_context=True)
    assert "informe.pdf" in prompt
    assert "7 páginas" in prompt
    assert "Referencia unívoca" in prompt
    assert "Documentos PDF cargados" in prompt
    assert "Soporte de PDFs" in prompt


def test_system_prompt_without_pdfs_omits_pdf_section(monkeypatch):
    monkeypatch.setattr("app.agent.loop.list_pdf_documents", lambda: [])
    prompt = build_system_prompt()
    assert "Ninguno en este momento" not in prompt
    assert "Documentos PDF cargados" not in prompt
    assert "Soporte de PDFs" not in prompt
    assert "list_pdfs" not in prompt
    assert "panel izquierdo" not in prompt.lower()
    assert "no hay PDFs" not in prompt.lower()
    assert "# Saludos y charla casual" in prompt
    assert "# Modo resolutivo" in prompt
    assert "# Rol" in prompt
    assert "Tu prioridad es resolver" in prompt
    assert "No termines cada respuesta" in prompt
    assert "# Recomendaciones e ideas abiertas" in prompt
    assert "usa web_search antes de responder" in prompt
    assert "web_search" in prompt
    assert "file_operations" in prompt


def test_select_tool_definitions_filters_pdf_tools():
    registry = create_tool_registry()
    tools = select_tool_definitions(registry, "¿Qué hora es?")
    assert tools is not None
    names = {t["function"]["name"] for t in tools}
    assert "list_pdfs" not in names
    assert "get_datetime" in names
    assert select_tool_definitions(registry, "hola") is None
