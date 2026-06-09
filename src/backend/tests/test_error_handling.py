"""Tests para flujos de error, seguridad y validación."""

import pytest

from app.agent.tools.registry import create_tool_registry
from app.exceptions import (
    InvalidToolArgumentsException,
    SecurityException,
    ToolException,
)
from app.validators import (
    validate_string_arg,
    validate_int_arg,
    validate_path_arg,
)


@pytest.fixture
def registry():
    return create_tool_registry()


class TestValidators:
    """Tests para validadores de argumentos."""

    def test_validate_string_arg_valid(self):
        args = {"query": "test"}
        result = validate_string_arg(args, "query", required=True)
        assert result == "test"

    def test_validate_string_arg_missing_required(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_string_arg({}, "query", required=True)

    def test_validate_string_arg_min_length(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_string_arg({"q": "x"}, "q", min_length=5)

    def test_validate_string_arg_max_length(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_string_arg({"text": "a" * 1001}, "text", max_length=1000)

    def test_validate_int_arg_valid(self):
        result = validate_int_arg({"page": 5}, "page", min_value=1)
        assert result == 5

    def test_validate_int_arg_invalid_type(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_int_arg({"page": "abc"}, "page")

    def test_validate_int_arg_min_value(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_int_arg({"page": 0}, "page", min_value=1)

    def test_validate_path_arg_blocks_traversal(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_path_arg({"path": "../../etc/passwd"}, "path")

    def test_validate_path_arg_blocks_absolute(self):
        with pytest.raises(InvalidToolArgumentsException):
            validate_path_arg({"path": "/etc/passwd"}, "path")


class TestSecurityTools:
    """Tests de seguridad en herramientas."""

    def test_path_traversal_in_read_file(self, registry):
        result = registry.execute("read_file", {"path": "../../etc/passwd"})
        assert "Error" in result

    def test_path_traversal_in_write_file(self, registry):
        result = registry.execute("write_file", {"path": "../../tmp/test.txt", "content": "hack"})
        assert "Error" in result

    def test_path_traversal_in_list_directory(self, registry):
        result = registry.execute("list_directory", {"path": "../../../"})
        assert "Error" in result

    def test_calculator_code_injection(self, registry):
        # Intento de inyectar código Python
        result = registry.execute("calculator", {"expression": "__import__('os').system('ls')"})
        assert "Error" in result

    def test_calculator_blacklist_import(self, registry):
        result = registry.execute("calculator", {"expression": "import_module('os')"})
        assert "Error" in result


class TestErrorHandling:
    """Tests para manejo de errores."""

    def test_missing_required_argument(self, registry):
        result = registry.execute("calculator", {})
        assert "Error" in result

    def test_invalid_argument_type(self, registry):
        result = registry.execute("calculator", {"expression": 123})
        assert "Error" in result

    def test_read_nonexistent_file(self, registry):
        result = registry.execute("read_file", {"path": "no_existe_12345.txt"})
        assert "Error" in result or "no existe" in result.lower()

    def test_read_directory_as_file(self, registry):
        result = registry.execute("read_file", {"path": "."})
        assert "Error" in result or "no es un archivo" in result.lower()

    def test_unknown_tool(self, registry):
        result = registry.execute("unknown_tool_xyz", {})
        assert "Error" in result
        assert "no encontrada" in result.lower()

    def test_list_nonexistent_directory(self, registry):
        result = registry.execute("list_directory", {"path": "no_existe_xyz"})
        assert "Error" in result


class TestToolArgumentValidation:
    """Tests para validación de argumentos en herramientas."""

    def test_read_pdf_empty_filename(self, registry):
        result = registry.execute("read_pdf", {"filename": ""})
        assert "Error" in result

    def test_read_pdf_invalid_page_start(self, registry):
        result = registry.execute("read_pdf", {"filename": "test.pdf", "page_start": "invalid"})
        assert "Error" in result

    def test_web_search_empty_query(self, registry):
        result = registry.execute("web_search", {"query": ""})
        assert "Error" in result

    def test_write_file_empty_path(self, registry):
        result = registry.execute("write_file", {"path": "", "content": "test"})
        assert "Error" in result


class TestBoundaryConditions:
    """Tests para condiciones límite."""

    def test_very_long_expression(self, registry):
        long_expr = " + ".join(["1"] * 1000)
        result = registry.execute("calculator", {"expression": long_expr})
        # Debería procesar o rechazar gracefully
        assert isinstance(result, str)

    def test_empty_directory_listing(self, registry):
        # Listar el directorio raíz debe funcionar sin crash
        result = registry.execute("list_directory", {"path": "."})
        assert isinstance(result, str)

    def test_calculator_division_by_zero(self, registry):
        result = registry.execute("calculator", {"expression": "1/0"})
        assert "Error" in result
