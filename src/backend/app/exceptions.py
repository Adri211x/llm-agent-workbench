"""Custom exceptions para el sistema."""


class AgentException(Exception):
    """Excepción base del agente."""

    pass


class LLMException(AgentException):
    """Error en comunicación con LLM."""

    pass


class LLMTimeoutException(LLMException):
    """Timeout en llamada a LLM."""

    pass


class LLMConnectionException(LLMException):
    """Fallo de conexión con LLM."""

    pass


class ToolException(AgentException):
    """Error en ejecución de herramienta."""

    pass


class InvalidToolArgumentsException(ToolException):
    """Argumentos inválidos para herramienta."""

    pass


class SecurityException(AgentException):
    """Excepción de seguridad (path traversal, etc)."""

    pass


class DocumentException(AgentException):
    """Error en manejo de documentos."""

    pass


class InvalidPDFException(DocumentException):
    """PDF inválido o corrupto."""

    pass
