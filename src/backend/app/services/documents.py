import re
import time
import unicodedata
from pathlib import Path
from typing import TypedDict

from pypdf import PdfReader

from app.config import settings
from app.metrics_bridge import record_pdf

PDF_DIR_NAME = "pdfs"
MAX_PDF_CHARS = 12000


class DocumentRecord(TypedDict):
    filename: str
    path: str
    size_bytes: int
    pages: int


# Obtiene o crea el directorio de PDFs en el workspace
def pdfs_dir() -> Path:
    path = settings.workspace_path / PDF_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


# Sanitiza nombres de archivo eliminando caracteres peligrosos
def sanitize_filename(name: str) -> str:
    base = Path(name).name.strip()
    base = unicodedata.normalize("NFKD", base)
    base = base.encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-zA-Z0-9._-]+", "_", base).strip("._")
    if not base.lower().endswith(".pdf"):
        base = f"{base}.pdf" if base else "documento.pdf"
    return base or "documento.pdf"


# Resuelve una ruta de PDF de forma segura evitando path traversal
def resolve_pdf_path(filename: str) -> Path:
    # Permitir prefijo "pdfs/" pero usarlo como identificador, no como ruta
    clean_filename = filename
    if filename.startswith("pdfs/"):
        clean_filename = filename[5:]  # Elimina el prefijo "pdfs/"
    
    # Rechazar rutas inválidas
    if ".." in clean_filename or "/" in clean_filename or "\\" in clean_filename:
        raise ValueError("Ruta inválida o fuera del workspace permitido.")

    workspace = settings.workspace_path
    clean = sanitize_filename(clean_filename)
    target = (pdfs_dir() / clean).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise ValueError("Ruta fuera del workspace permitido.")
    return target


# Extrae y devuelve texto de un PDF con límite de caracteres
def _extract_pdf_text_impl(
    path: Path,
    page_start: int = 1,
    page_end: int | None = None,
    max_chars: int = MAX_PDF_CHARS,
) -> str:
    reader = PdfReader(str(path))
    total_pages = len(reader.pages)
    if total_pages == 0:
        return "(PDF sin páginas)"

    start = max(1, page_start)
    end = min(page_end or total_pages, total_pages)
    if start > end:
        return f"Error: rango de páginas inválido (1-{total_pages})."

    parts: list[str] = []
    for page_num in range(start, end + 1):
        text = reader.pages[page_num - 1].extract_text() or ""
        parts.append(f"--- Página {page_num} ---\n{text.strip()}")

    content = "\n\n".join(parts).strip()
    header = f"Archivo: {path.name} | Páginas {start}-{end} de {total_pages}\n\n"
    full = header + content

    if len(full) > max_chars:
        return full[:max_chars] + "\n\n... (contenido truncado, usa page_start/page_end)"
    return full


def extract_pdf_text(
    path: Path,
    page_start: int = 1,
    page_end: int | None = None,
    max_chars: int = MAX_PDF_CHARS,
) -> str:
    started = time.perf_counter()
    total_pages = 0
    success = False
    try:
        try:
            total_pages = len(PdfReader(str(path)).pages)
        except Exception:
            total_pages = 0
        result = _extract_pdf_text_impl(path, page_start=page_start, page_end=page_end, max_chars=max_chars)
        success = True
        return result
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        try:
            size_bytes = path.stat().st_size if path.exists() else 0
        except OSError:
            size_bytes = 0
        record_pdf(path.name, size_bytes, elapsed_ms, total_pages, success)


# Lista todos los archivos PDF del directorio de workspace
def list_pdf_documents() -> list[DocumentRecord]:
    docs: list[DocumentRecord] = []
    for path in sorted(pdfs_dir().glob("*.pdf"), key=lambda p: p.name.lower()):
        try:
            pages = len(PdfReader(str(path)).pages)
        except Exception:
            pages = 0
        docs.append(
            {
                "filename": path.name,
                "path": f"{PDF_DIR_NAME}/{path.name}",
                "size_bytes": path.stat().st_size,
                "pages": pages,
            }
        )
    return docs


# Guarda un PDF subido validando formato y tamaño
def save_uploaded_pdf(filename: str, data: bytes, max_bytes: int) -> DocumentRecord:
    if len(data) > max_bytes:
        raise ValueError(f"El archivo supera el límite de {max_bytes // (1024 * 1024)} MB.")

    if not data.startswith(b"%PDF"):
        # Algunos PDFs tienen bytes iniciales antes del header (BOM, espacios)
        header_pos = data.find(b"%PDF")
        if header_pos == -1:
            raise ValueError("El archivo no parece ser un PDF válido.")
        data = data[header_pos:]

    safe_name = sanitize_filename(filename)
    target = pdfs_dir() / safe_name
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        counter = 1
        while target.exists():
            target = pdfs_dir() / f"{stem}_{counter}{suffix}"
            counter += 1

    target.write_bytes(data)
    try:
        pages = len(PdfReader(str(target)).pages)
    except Exception:
        pages = 0
    return {
        "filename": target.name,
        "path": f"{PDF_DIR_NAME}/{target.name}",
        "size_bytes": target.stat().st_size,
        "pages": pages,
    }


# Elimina un archivo PDF del workspace
def delete_pdf(filename: str) -> None:
    target = resolve_pdf_path(filename)
    if not target.exists():
        raise FileNotFoundError(f"PDF '{filename}' no encontrado.")
    target.unlink()


def clear_all_pdfs() -> int:
    """Elimina todos los archivos PDF del directorio de workspace."""
    pdf_dir = pdfs_dir()
    count = 0
    for pdf_file in pdf_dir.glob("*.pdf"):
        try:
            pdf_file.unlink()
            count += 1
        except Exception:
            pass
    return count
