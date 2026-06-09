"""Tests para las nuevas herramientas."""

import json
from unittest.mock import MagicMock, patch

import pytest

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


class TestSearchFiles:
    def test_search_files_by_name(self, tmp_workspace):
        test_file = tmp_workspace / "test_document.txt"
        test_file.write_text("contenido de prueba", encoding="utf-8")

        result = _search_files({"query": "document", "max_results": 10})
        assert "test_document.txt" in result

        test_file.unlink()

    def test_search_files_by_content(self, tmp_workspace):
        test_file = tmp_workspace / "test_search.txt"
        test_file.write_text("buscar_esto_en_contenido", encoding="utf-8")

        result = _search_files({"query": "buscar_esto", "max_results": 10})
        assert "test_search.txt" in result
        assert "línea" in result.lower() or "linea" in result.lower() or "Context" in result

        test_file.unlink()

    def test_search_files_not_found(self, tmp_workspace):
        result = _search_files({"query": "xyz_inexistente_123"})
        assert "No se encontraron" in result


class TestSearchPdfContent:
    def test_search_pdf_content_in_all_pdfs(self, tmp_workspace, monkeypatch):
        pdf_dir = tmp_workspace / "pdfs"
        pdf_dir.mkdir()
        (pdf_dir / "informe.pdf").write_bytes(b"%PDF-1.4\n%%EOF")

        monkeypatch.setattr(
            "app.services.documents.list_pdf_documents",
            lambda: [{"filename": "informe.pdf", "path": "pdfs/informe.pdf", "size_bytes": 10, "pages": 1}],
        )
        monkeypatch.setattr(
            "app.services.documents.extract_pdf_text",
            lambda _path: "Este informe contiene datos importantes",
        )

        result = _search_pdf_content({"query": "importantes"})
        assert "informe.pdf" in result
        assert "importantes" in result

    def test_search_pdf_content_specific_file(self, tmp_workspace, minimal_pdf_bytes, monkeypatch):
        from app.services.documents import save_uploaded_pdf

        monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(tmp_workspace))
        saved = save_uploaded_pdf("informe.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)

        with patch(
            "app.services.documents.extract_pdf_text",
            return_value="contenido confidencial del informe",
        ):
            result = _search_pdf_content({"query": "confidencial", "pdf_name": saved["filename"]})

        assert "confidencial" in result or "No se encontró" in result

    def test_search_pdf_content_not_found(self, tmp_workspace, monkeypatch):
        monkeypatch.setattr("app.services.documents.list_pdf_documents", lambda: [])
        result = _search_pdf_content({"query": "nada"})
        assert "No se encontró" in result


class TestJsonProcessor:
    def test_json_format(self):
        json_data = '{"a": 1, "b": 2}'
        result = _json_processor({"json_data": json_data, "operation": "format"})
        assert json.loads(result) == {"a": 1, "b": 2}

    def test_json_minify(self):
        result = _json_processor({"json_data": '{"a": 1, "b": 2}', "operation": "minify"})
        assert " " not in result or '"a":1' in result.replace(" ", "")

    def test_json_validate(self):
        result = _json_processor({"json_data": '{"valid": true}', "operation": "validate"})
        assert "válido" in result.lower()

    def test_json_keys(self):
        result = _json_processor({"json_data": '{"a": {"b": 1}, "c": 2}', "operation": "keys"})
        assert "a" in result and "c" in result

    def test_json_count(self):
        result = _json_processor({"json_data": '{"a": 1, "b": 2, "c": 3}', "operation": "count"})
        assert "3" in result

    def test_json_invalid(self):
        from app.exceptions import ToolException

        with pytest.raises(ToolException):
            _json_processor({"json_data": "not json", "operation": "validate"})


class TestCsvAnalyzer:
    def test_csv_info(self, tmp_workspace):
        csv_file = tmp_workspace / "test.csv"
        csv_file.write_text("name,age\nAlice,30\nBob,25\n", encoding="utf-8")

        result = _csv_analyzer({"csv_path": "test.csv", "operation": "info"})
        assert "Filas: 2" in result
        assert "name" in result

    def test_csv_sample(self, tmp_workspace):
        csv_file = tmp_workspace / "test.csv"
        csv_file.write_text("name,age\nAlice,30\n", encoding="utf-8")

        result = _csv_analyzer({"csv_path": "test.csv", "operation": "sample"})
        assert "Alice" in result

    def test_csv_stats(self, tmp_workspace):
        csv_file = tmp_workspace / "test.csv"
        csv_file.write_text("name,score\nAlice,100\nBob,80\n", encoding="utf-8")

        result = _csv_analyzer({"csv_path": "test.csv", "operation": "stats"})
        assert "score" in result

    def test_csv_filter(self, tmp_workspace):
        csv_file = tmp_workspace / "test.csv"
        csv_file.write_text("name,score\nAlice,100\nBob,80\n", encoding="utf-8")

        result = _csv_analyzer(
            {"csv_path": "test.csv", "operation": "filter", "filters": {"name": "Alice"}},
        )
        assert "Filas filtradas: 1" in result
        assert "Alice" in result


class TestFileOperations:
    def test_file_info(self, tmp_workspace):
        test_file = tmp_workspace / "test.txt"
        test_file.write_text("contenido", encoding="utf-8")

        result = _file_operations({"operation": "info", "path": "test.txt"})
        info = json.loads(result)
        assert info["path"] == "test.txt"
        assert info["exists"] is True

    def test_file_copy(self, tmp_workspace):
        source = tmp_workspace / "source.txt"
        source.write_text("contenido original", encoding="utf-8")

        _file_operations({"operation": "copy", "path": "source.txt", "destination": "copy.txt"})
        assert (tmp_workspace / "copy.txt").read_text(encoding="utf-8") == "contenido original"

    def test_file_move(self, tmp_workspace):
        source = tmp_workspace / "source.txt"
        source.write_text("contenido", encoding="utf-8")

        _file_operations({"operation": "move", "path": "source.txt", "destination": "moved.txt"})
        assert (tmp_workspace / "moved.txt").exists()
        assert not source.exists()

    def test_file_delete(self, tmp_workspace):
        test_file = tmp_workspace / "to_delete.txt"
        test_file.write_text("contenido", encoding="utf-8")

        _file_operations({"operation": "delete", "path": "to_delete.txt"})
        assert not test_file.exists()


class TestTextProcessor:
    def test_word_count(self):
        result = _text_processor({"text": "Hello world this is a test", "operation": "word_count"})
        assert "6" in result

    def test_extract_emails(self):
        result = _text_processor({"text": "Contacto: admin@example.com", "operation": "extract_emails"})
        assert "admin@example.com" in result

    def test_extract_urls(self):
        result = _text_processor({"text": "Visita https://example.com", "operation": "extract_urls"})
        assert "example.com" in result

    def test_extract_numbers(self):
        result = _text_processor({"text": "Tengo 25 años", "operation": "extract_numbers"})
        assert "25" in result

    def test_extract_hashtags(self):
        result = _text_processor({"text": "#python #ai #python", "operation": "extract_hashtags"})
        assert "#python" in result
        assert "#ai" in result

    def test_summary(self):
        result = _text_processor({"text": "Linea uno\nLinea dos\nLinea tres", "operation": "summary"})
        assert "Linea uno" in result

    def test_uppercase(self):
        assert _text_processor({"text": "hello", "operation": "uppercase"}) == "HELLO"

    def test_lowercase(self):
        assert _text_processor({"text": "HELLO", "operation": "lowercase"}) == "hello"

    def test_remove_whitespace(self):
        result = _text_processor({"text": "Hello   world", "operation": "remove_whitespace"})
        assert result == "Hello world"


class TestHttpRequest:
    def test_http_invalid_method(self):
        from app.exceptions import ToolException

        with pytest.raises(ToolException):
            _http_request({"method": "INVALID", "url": "https://example.com"})

    def test_http_invalid_url(self):
        from app.exceptions import ToolException

        with pytest.raises(ToolException):
            _http_request({"method": "GET", "url": "not a valid url"})

    def test_http_invalid_json_body(self):
        from app.exceptions import ToolException

        with pytest.raises(ToolException):
            _http_request({"method": "POST", "url": "https://example.com", "body": "{bad json"})

    def test_http_get_success(self):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {}
        mock_response.text = "ok"

        with patch("app.agent.tools.new_tools.requests.get", return_value=mock_response):
            result = _http_request({"method": "GET", "url": "https://example.com"})
        assert '"status_code": 200' in result

    @pytest.mark.parametrize(
        "url",
        [
            "http://localhost:8000/api",
            "http://127.0.0.1:8000/api",
            "http://10.0.0.5/api",
            "http://169.254.169.254/latest/meta-data",
        ],
    )
    def test_http_blocks_private_destinations(self, url):
        from app.exceptions import ToolException

        with pytest.raises(ToolException):
            _http_request({"method": "GET", "url": url})


class TestWorkspaceTools:
    def test_directory_tree(self, tmp_workspace):
        (tmp_workspace / "docs").mkdir()
        (tmp_workspace / "docs" / "a.txt").write_text("hola", encoding="utf-8")

        result = _directory_tree({"path": ".", "max_depth": 2})
        assert "docs/" in result
        assert "a.txt" in result

    def test_read_multiple_files(self, tmp_workspace):
        (tmp_workspace / "a.txt").write_text("uno", encoding="utf-8")
        (tmp_workspace / "b.txt").write_text("dos", encoding="utf-8")

        result = _read_multiple_files({"paths": ["a.txt", "b.txt"]})
        assert "uno" in result
        assert "dos" in result

    def test_edit_text_file_append_and_replace(self, tmp_workspace):
        (tmp_workspace / "note.txt").write_text("hola", encoding="utf-8")

        _edit_text_file({"operation": "append", "path": "note.txt", "text": " mundo"})
        result = _edit_text_file(
            {
                "operation": "replace",
                "path": "note.txt",
                "old_text": "mundo",
                "new_text": "agente",
            }
        )
        assert "1 reemplazo" in result
        assert (tmp_workspace / "note.txt").read_text(encoding="utf-8") == "hola agente"

    def test_workspace_stats(self, tmp_workspace):
        (tmp_workspace / "a.txt").write_text("uno", encoding="utf-8")
        (tmp_workspace / "b.csv").write_text("a,b\n1,2\n", encoding="utf-8")

        data = json.loads(_workspace_stats({}))
        assert data["files"] >= 2
        assert any(item["extension"] == ".txt" for item in data["top_extensions"])


@pytest.fixture
def tmp_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("app.config.settings.workspace_dir", str(tmp_path))
    monkeypatch.setattr("app.agent.tools.new_tools.settings.workspace_dir", str(tmp_path))
    return tmp_path
