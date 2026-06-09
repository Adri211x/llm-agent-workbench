"""Tests del servicio de documentos PDF."""

from __future__ import annotations

from pathlib import Path

import pytest
from pypdf import PdfWriter

from app.services.documents import (
    PDF_DIR_NAME,
    clear_all_pdfs,
    delete_pdf,
    extract_pdf_text,
    list_pdf_documents,
    pdfs_dir,
    resolve_pdf_path,
    sanitize_filename,
    save_uploaded_pdf,
)


def _create_sample_pdf(path: Path, pages: int = 1) -> None:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    with open(path, "wb") as handle:
        writer.write(handle)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.documents.settings.workspace_dir", str(tmp_path))
    return tmp_path


# --- sanitize_filename ---


def test_sanitize_filename_basic_and_traversal():
    assert sanitize_filename("Informe Anual.pdf") == "Informe_Anual.pdf"
    assert sanitize_filename("doc").endswith(".pdf")
    assert sanitize_filename("../../etc/passwd.pdf").endswith(".pdf")
    assert ".." not in sanitize_filename("../../hack.pdf")


def test_sanitize_filename_replaces_invalid_chars():
    assert sanitize_filename("mi archivo: importante.pdf") == "mi_archivo_importante.pdf"


# --- resolve_pdf_path ---


def test_resolve_pdf_path_normalizes_prefix(workspace):
    assert resolve_pdf_path("informe.pdf").parent.name == PDF_DIR_NAME
    with_prefix = resolve_pdf_path("pdfs/informe.pdf")
    assert with_prefix.parent.name == PDF_DIR_NAME
    assert with_prefix.name == "informe.pdf"


def test_resolve_pdf_path_rejects_nested_paths(workspace):
    with pytest.raises(ValueError, match="inválida"):
        resolve_pdf_path("pdfs/subdir/doc.pdf")


def test_resolve_pdf_path_blocks_traversal(workspace):
    with pytest.raises(ValueError):
        resolve_pdf_path("../../etc/passwd")


# --- save / list / delete ---


def test_save_and_list_pdf(workspace, minimal_pdf_bytes):
    pdfs_dir()
    saved = save_uploaded_pdf("test.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    assert saved["filename"] == "test.pdf"
    assert saved["path"] == f"{PDF_DIR_NAME}/test.pdf"
    assert (workspace / PDF_DIR_NAME / "test.pdf").exists()

    docs = list_pdf_documents()
    assert len(docs) == 1
    assert docs[0]["filename"] == "test.pdf"


def test_save_duplicate_pdf_adds_suffix(workspace, minimal_pdf_bytes):
    save_uploaded_pdf("informe.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    second = save_uploaded_pdf("informe.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    assert second["filename"] == "informe_1.pdf"


def test_save_pdf_accepts_header_offset(workspace):
    record = save_uploaded_pdf("offset.pdf", b"  \n\r  %PDF-1.4\n%%EOF", max_bytes=1024 * 1024)
    assert (pdfs_dir() / record["filename"]).exists()


def test_delete_pdf(workspace, minimal_pdf_bytes):
    save_uploaded_pdf("borrar.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    delete_pdf("borrar.pdf")
    assert not resolve_pdf_path("borrar.pdf").exists()


def test_clear_all_pdfs(workspace, minimal_pdf_bytes):
    save_uploaded_pdf("a.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    save_uploaded_pdf("b.pdf", minimal_pdf_bytes, max_bytes=1024 * 1024)
    assert clear_all_pdfs() == 2
    assert list_pdf_documents() == []


def test_reject_invalid_pdf(workspace):
    with pytest.raises(ValueError, match="PDF válido"):
        save_uploaded_pdf("bad.pdf", b"not a pdf", max_bytes=1024)


def test_reject_oversized_pdf(workspace, minimal_pdf_bytes):
    with pytest.raises(ValueError, match="límite"):
        save_uploaded_pdf("big.pdf", minimal_pdf_bytes, max_bytes=10)


def test_list_pdf_documents_handles_invalid_pdf(workspace):
    pdf_dir = workspace / "pdfs"
    pdf_dir.mkdir()
    (pdf_dir / "bad.pdf").write_bytes(b"no es pdf")

    documents = list_pdf_documents()
    assert documents[0]["pages"] == 0


# --- extract_pdf_text ---


def test_extract_pdf_text_header_and_pages(workspace):
    pdf_path = workspace / "sample.pdf"
    _create_sample_pdf(pdf_path, pages=2)
    content = extract_pdf_text(pdf_path, page_start=1, page_end=2, max_chars=1000)
    assert "Archivo: sample.pdf" in content
    assert "Páginas 1-2" in content


def test_extract_pdf_text_truncates(workspace):
    pdf_path = workspace / "sample.pdf"
    _create_sample_pdf(pdf_path, pages=1)
    truncated = extract_pdf_text(pdf_path, page_start=1, page_end=1, max_chars=10)
    assert "... (contenido truncado" in truncated
