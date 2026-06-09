"""Validadores para argumentos de herramientas."""

from typing import Any

from app.exceptions import InvalidToolArgumentsException


def validate_string_arg(
    args: dict[str, Any],
    key: str,
    required: bool = True,
    min_length: int = 1,
    max_length: int = 10000,
) -> str:
    """Valida un argumento string."""
    if key not in args:
        if required:
            raise InvalidToolArgumentsException(f"Argumento requerido: {key}")
        return ""

    value = args[key]
    if not isinstance(value, str):
        raise InvalidToolArgumentsException(f"{key} debe ser string, got {type(value).__name__}")

    value = value.strip()
    if required and not value:
        raise InvalidToolArgumentsException(f"Argumento {key} no puede estar vacío")

    if len(value) < min_length:
        raise InvalidToolArgumentsException(
            f"{key} debe tener al menos {min_length} caracteres"
        )

    if len(value) > max_length:
        raise InvalidToolArgumentsException(
            f"{key} debe tener máximo {max_length} caracteres"
        )

    return value


def validate_int_arg(
    args: dict[str, Any],
    key: str,
    required: bool = False,
    default: int = 0,
    min_value: int | None = None,
    max_value: int | None = None,
) -> int:
    """Valida un argumento entero."""
    if key not in args:
        if required:
            raise InvalidToolArgumentsException(f"Argumento requerido: {key}")
        return default

    value = args[key]
    try:
        value = int(value)
    except (ValueError, TypeError):
        raise InvalidToolArgumentsException(f"{key} debe ser un número entero")

    if min_value is not None and value < min_value:
        raise InvalidToolArgumentsException(f"{key} debe ser >= {min_value}")

    if max_value is not None and value > max_value:
        raise InvalidToolArgumentsException(f"{key} debe ser <= {max_value}")

    return value


def validate_path_arg(
    args: dict[str, Any],
    key: str,
    required: bool = True,
) -> str:
    """Valida un argumento de ruta."""
    value = validate_string_arg(args, key, required=required, min_length=1 if required else 0)
    
    # Detectar path traversal
    if ".." in value or value.startswith("/"):
        raise InvalidToolArgumentsException(f"Ruta inválida: {key}")
    
    return value
