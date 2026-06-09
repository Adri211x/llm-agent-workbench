from typing import Any, Literal

from pydantic import BaseModel, Field


class HistoryToolCall(BaseModel):
    id: str = ""
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: str = ""


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_call_id: str | None = None
    name: str | None = None
    tool_calls: list[HistoryToolCall] | None = None


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=32000)
    history: list[ChatMessage] = Field(default_factory=list)
    system_prompt: str | None = None


class ToolCallInfo(BaseModel):
    name: str
    arguments: dict[str, Any]
    result: str


class ChatResponse(BaseModel):
    reply: str
    tool_calls: list[ToolCallInfo] = Field(default_factory=list)
    iterations: int = 0


class ToolInfo(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class HealthResponse(BaseModel):
    status: str
    llm_reachable: bool
    llm_model: str
    tools_count: int
    server_boot_id: str
    agent_version: str = "0"


class DocumentInfo(BaseModel):
    filename: str
    path: str
    size_bytes: int
    pages: int


class UploadResponse(BaseModel):
    message: str
    document: DocumentInfo

