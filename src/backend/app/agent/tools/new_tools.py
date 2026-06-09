"""
Nuevas herramientas avanzadas para el agente:
- search_files: Busca archivos por nombre/contenido
- search_pdf_content: Busca texto en PDFs
- json_processor: Valida y procesa JSON
- csv_analyzer: Analiza CSVs
- file_operations: Operaciones avanzadas de archivos
- text_processor: Procesa y analiza texto
- http_request: Realiza requests HTTP seguros
- directory_tree: Muestra estructura del workspace
- read_multiple_files: Lee varios archivos de texto de una vez
- edit_text_file: Aplica ediciones controladas sobre archivos de texto
- workspace_stats: Resume uso y tipos de archivos del workspace
"""

import json
import csv
import ipaddress
import re
import requests
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from datetime import datetime

from app.config import settings
from app.exceptions import (
    InvalidToolArgumentsException,
    SecurityException,
    ToolException,
)
from log_ui.backend.logging_hub import log_hub
from app.validators import validate_string_arg, validate_int_arg, validate_path_arg


def _safe_resolve_path(relative_path: str) -> Path:
    """Resuelve una ruta de forma segura contra path traversal."""
    workspace = settings.workspace_path
    target = (workspace / relative_path).resolve()
    try:
        target.relative_to(workspace)
    except ValueError as exc:
        raise SecurityException("Intento de acceso fuera del workspace permitido.")
    return target


def _validate_public_http_url(url: str) -> None:
    """Bloquea destinos SSRF obvios: localhost, IPs privadas y metadatos cloud."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ToolException("URL inválida")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ToolException("URL inválida")

    if host in {"localhost", "0", "metadata.google.internal"}:
        raise ToolException("Destino HTTP no permitido")
    if host.endswith(".localhost") or host.endswith(".local"):
        raise ToolException("Destino HTTP no permitido")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise ToolException("Destino HTTP no permitido")


# ============================================================================
# BÚSQUEDA Y ANÁLISIS
# ============================================================================

def _search_files(args: dict[str, Any]) -> str:
    """Busca archivos en workspace por nombre o contenido."""
    query = validate_string_arg(args, "query", min_length=1, max_length=200)
    file_type = args.get("file_type", "")  # Ej: "txt", "py", "pdf"
    max_results = validate_int_arg(args, "max_results", default=20, min_value=1, max_value=100)
    
    try:
        workspace = settings.workspace_path
        results = []
        
        # Buscar por nombre
        for path in workspace.rglob("*"):
            if path.is_file():
                name_match = query.lower() in path.name.lower()
                type_match = not file_type or path.suffix.lstrip(".").lower() == file_type.lower()
                
                if name_match and type_match and len(results) < max_results:
                    results.append({
                        "path": str(path.relative_to(workspace)),
                        "type": "filename_match",
                        "size": path.stat().st_size
                    })
        
        # Buscar por contenido (solo en archivos de texto)
        if len(results) < max_results:
            for path in workspace.rglob("*"):
                if path.is_file() and path.suffix in {".txt", ".py", ".json", ".md", ".csv"}:
                    try:
                        content = path.read_text(encoding="utf-8", errors="ignore")
                        if query.lower() in content.lower():
                            # Encontrar contexto
                            lines = content.split("\n")
                            matching_lines = [
                                (i, line) for i, line in enumerate(lines)
                                if query.lower() in line.lower()
                            ]
                            
                            if matching_lines and len(results) < max_results:
                                context = matching_lines[0][1][:100]
                                results.append({
                                    "path": str(path.relative_to(workspace)),
                                    "type": "content_match",
                                    "line": matching_lines[0][0] + 1,
                                    "context": context
                                })
                    except (OSError, UnicodeDecodeError):
                        pass
        
        if not results:
            return f"No se encontraron archivos coincidentes con: {query}"
        
        output = f"Encontrados {len(results)} archivo(s):\n"
        for i, r in enumerate(results, 1):
            if r["type"] == "filename_match":
                output += f"\n{i}. {r['path']} (tamaño: {r['size']} bytes)"
            else:
                output += f"\n{i}. {r['path']} (línea {r['line']})\n   Context: {r['context']}"
        
        return output
    except Exception as exc:
        raise ToolException(f"Error en búsqueda de archivos: {exc}") from exc


def _search_pdf_content(args: dict[str, Any]) -> str:
    """Busca texto específico dentro de PDFs."""
    query = validate_string_arg(args, "query", min_length=1, max_length=200)
    pdf_name = str(args.get("pdf_name", "") or "").strip()
    context_lines = validate_int_arg(args, "context_lines", default=2, min_value=0, max_value=5)
    
    try:
        from app.services.documents import extract_pdf_text, list_pdf_documents, resolve_pdf_path

        pdfs_to_search: list[Path] = []

        if pdf_name:
            try:
                pdf_path = resolve_pdf_path(pdf_name)
            except ValueError as exc:
                raise ToolException(str(exc)) from exc
            if pdf_path.exists() and pdf_path.suffix.lower() == ".pdf":
                pdfs_to_search.append(pdf_path)
        else:
            for doc in list_pdf_documents():
                pdf_path = settings.workspace_path / doc["path"]
                if pdf_path.exists():
                    pdfs_to_search.append(pdf_path)
        
        results = []
        for pdf_path in pdfs_to_search:
            try:
                text = extract_pdf_text(pdf_path)
                lines = text.split("\n")
                
                for i, line in enumerate(lines):
                    if query.lower() in line.lower():
                        context_start = max(0, i - context_lines)
                        context_end = min(len(lines), i + context_lines + 1)
                        context = "\n".join(lines[context_start:context_end])
                        
                        results.append({
                            "pdf": pdf_path.name,
                            "line": i + 1,
                            "context": context
                        })
                        
                        if len(results) >= 10:
                            break
            except Exception as e:
                log_hub.log(f"Error procesando {pdf_path.name}: {e}", category="tool", level="WARNING")
        
        if not results:
            return f"No se encontró '{query}' en los PDFs disponibles."
        
        output = f"Encontrados {len(results)} coincidencia(s):\n"
        for i, r in enumerate(results, 1):
            output += f"\n{i}. {r['pdf']} (línea {r['line']}):\n{r['context']}\n"
        
        return output
    except Exception as exc:
        raise ToolException(f"Error en búsqueda de PDFs: {exc}") from exc


def _directory_tree(args: dict[str, Any]) -> str:
    """Muestra un arbol compacto del workspace."""
    path = validate_path_arg(args, "path", required=False) or "."
    max_depth = validate_int_arg(args, "max_depth", default=2, min_value=0, max_value=5)
    max_entries = validate_int_arg(args, "max_entries", default=120, min_value=1, max_value=500)

    try:
        workspace = settings.workspace_path
        root = _safe_resolve_path(path)
        if not root.exists():
            raise ToolException(f"Ruta no encontrada: {path}")
        if not root.is_dir():
            raise ToolException(f"La ruta no es un directorio: {path}")

        lines = [f"{root.relative_to(workspace) if root != workspace else '.'}/"]
        count = 0

        def walk(current: Path, depth: int, prefix: str = "") -> None:
            nonlocal count
            if depth > max_depth or count >= max_entries:
                return
            entries = sorted(current.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
            for index, entry in enumerate(entries):
                if count >= max_entries:
                    return
                connector = "`- " if index == len(entries) - 1 else "|- "
                suffix = "/" if entry.is_dir() else ""
                lines.append(f"{prefix}{connector}{entry.name}{suffix}")
                count += 1
                if entry.is_dir():
                    extension = "   " if index == len(entries) - 1 else "|  "
                    walk(entry, depth + 1, prefix + extension)

        walk(root, 1)
        if count >= max_entries:
            lines.append(f"... limite de {max_entries} entradas alcanzado")
        return "\n".join(lines)
    except (ToolException, SecurityException):
        raise
    except OSError as exc:
        raise ToolException(f"Error generando arbol: {exc}") from exc


def _read_multiple_files(args: dict[str, Any]) -> str:
    """Lee varios archivos de texto dentro del workspace."""
    paths = args.get("paths")
    if not isinstance(paths, list) or not paths:
        raise InvalidToolArgumentsException("paths debe ser una lista no vacia")
    if len(paths) > 10:
        raise InvalidToolArgumentsException("paths permite como maximo 10 archivos")

    max_chars_per_file = validate_int_arg(args, "max_chars_per_file", default=4000, min_value=200, max_value=12000)
    parts: list[str] = []
    for raw_path in paths:
        if not isinstance(raw_path, str):
            raise InvalidToolArgumentsException("Todos los paths deben ser strings")
        path = validate_path_arg({"path": raw_path}, "path", required=True)
        target = _safe_resolve_path(path)
        if not target.exists():
            parts.append(f"--- {path} ---\nError: archivo no encontrado")
            continue
        if not target.is_file():
            parts.append(f"--- {path} ---\nError: no es un archivo")
            continue
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars_per_file:
            content = content[:max_chars_per_file] + "\n... (truncado)"
        parts.append(f"--- {path} ---\n{content}")

    return "\n\n".join(parts)


def _edit_text_file(args: dict[str, Any]) -> str:
    """Edita un archivo de texto con operaciones simples y controladas."""
    path = validate_path_arg(args, "path", required=True)
    operation = validate_string_arg(args, "operation", min_length=1, max_length=30)
    target = _safe_resolve_path(path)

    if operation not in {"append", "prepend", "replace"}:
        raise ToolException("Operacion desconocida: usa append, prepend o replace")

    if operation in {"append", "prepend"}:
        text = args.get("text")
        if not isinstance(text, str) or not text:
            raise InvalidToolArgumentsException("text debe ser string no vacio")
        if len(text) > 50000:
            raise InvalidToolArgumentsException("text debe tener maximo 50000 caracteres")
        original = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        target.parent.mkdir(parents=True, exist_ok=True)
        new_content = original + text if operation == "append" else text + original
        target.write_text(new_content, encoding="utf-8")
        return f"Archivo '{path}' actualizado con {operation} ({len(text)} caracteres)."

    old_text = args.get("old_text")
    new_text = args.get("new_text")
    if not isinstance(old_text, str) or not old_text:
        raise InvalidToolArgumentsException("old_text debe ser string no vacio")
    if not isinstance(new_text, str):
        raise InvalidToolArgumentsException("new_text debe ser string")
    if len(old_text) > 20000:
        raise InvalidToolArgumentsException("old_text debe tener maximo 20000 caracteres")
    if len(new_text) > 50000:
        raise InvalidToolArgumentsException("new_text debe tener maximo 50000 caracteres")
    max_replacements = validate_int_arg(args, "max_replacements", default=1, min_value=1, max_value=100)
    if not target.exists() or not target.is_file():
        raise ToolException(f"Archivo '{path}' no existe")
    original = target.read_text(encoding="utf-8", errors="replace")
    occurrences = original.count(old_text)
    if occurrences == 0:
        return f"No se encontro el texto indicado en '{path}'."
    new_content = original.replace(old_text, new_text, max_replacements)
    replaced = min(occurrences, max_replacements)
    target.write_text(new_content, encoding="utf-8")
    return f"Archivo '{path}' actualizado: {replaced} reemplazo(s)."


def _workspace_stats(args: dict[str, Any]) -> str:
    """Resume archivos, extensiones y tamanos dentro del workspace."""
    max_biggest = validate_int_arg(args, "max_biggest", default=10, min_value=1, max_value=50)
    workspace = settings.workspace_path
    files = [path for path in workspace.rglob("*") if path.is_file()]

    total_size = 0
    by_ext: dict[str, int] = {}
    biggest: list[tuple[int, Path]] = []
    for path in files:
        try:
            size = path.stat().st_size
        except OSError:
            continue
        total_size += size
        ext = path.suffix.lower() or "(sin extension)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        biggest.append((size, path))

    top_ext = sorted(by_ext.items(), key=lambda item: item[1], reverse=True)[:10]
    top_files = sorted(biggest, key=lambda item: item[0], reverse=True)[:max_biggest]
    return json.dumps(
        {
            "workspace": str(workspace),
            "files": len(files),
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "top_extensions": [{"extension": ext, "count": count} for ext, count in top_ext],
            "biggest_files": [
                {"path": str(path.relative_to(workspace)), "size_bytes": size}
                for size, path in top_files
            ],
        },
        indent=2,
        ensure_ascii=False,
    )


# ============================================================================
# PROCESAMIENTO DE DATOS
# ============================================================================

def _json_processor(args: dict[str, Any]) -> str:
    """Valida, formatea y transforma JSON."""
    json_data = validate_string_arg(args, "json_data", min_length=2, max_length=50000)
    operation = validate_string_arg(args, "operation", min_length=1, max_length=50)
    
    try:
        # Parse JSON
        try:
            data = json.loads(json_data)
        except json.JSONDecodeError as e:
            raise ToolException(f"JSON inválido: {e}")
        
        if operation == "format":
            # Formatea con indentación
            formatted = json.dumps(data, indent=2, ensure_ascii=False)
            return formatted
        
        elif operation == "minify":
            # Minimiza (sin espacios)
            minified = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            return minified
        
        elif operation == "validate":
            # Solo valida
            return "JSON válido"
        
        elif operation == "keys":
            # Extrae todas las claves
            def extract_keys(obj, prefix=""):
                keys = []
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        full_key = f"{prefix}.{k}" if prefix else k
                        keys.append(full_key)
                        keys.extend(extract_keys(v, full_key))
                elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
                    keys.extend(extract_keys(obj[0], f"{prefix}[0]"))
                return keys
            
            keys = extract_keys(data)
            return "Claves encontradas:\n" + "\n".join(f"- {k}" for k in keys[:50])
        
        elif operation == "count":
            # Cuenta elementos
            count = len(data) if isinstance(data, (dict, list)) else 1
            return f"Elementos: {count}"
        
        else:
            raise ToolException(f"Operación desconocida: {operation}")
    
    except ToolException:
        raise
    except Exception as exc:
        raise ToolException(f"Error procesando JSON: {exc}") from exc


def _csv_analyzer(args: dict[str, Any]) -> str:
    """Analiza archivos CSV."""
    csv_path = validate_path_arg(args, "csv_path", required=True)
    operation = validate_string_arg(args, "operation", min_length=1, max_length=50)
    filters = args.get("filters", {})
    
    try:
        target = _safe_resolve_path(csv_path)
        
        if not target.exists() or target.suffix.lower() != ".csv":
            raise ToolException(f"Archivo CSV no válido: {csv_path}")
        
        with open(target, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        
        if not rows:
            return "CSV vacío"
        
        if operation == "info":
            # Información general
            return f"Filas: {len(rows)}\nColumnas: {', '.join(rows[0].keys())}"
        
        elif operation == "sample":
            # Muestra primeras filas
            sample_count = min(5, len(rows))
            output = "Primeras filas:\n"
            for i, row in enumerate(rows[:sample_count], 1):
                output += f"\n{i}. " + " | ".join(f"{k}={v}" for k, v in row.items())
            return output
        
        elif operation == "stats":
            # Estadísticas por columna (si son números)
            stats = {}
            for col in rows[0].keys():
                values = []
                for row in rows:
                    try:
                        values.append(float(row[col]))
                    except ValueError:
                        break
                
                if values:
                    stats[col] = {
                        "min": min(values),
                        "max": max(values),
                        "avg": sum(values) / len(values),
                        "count": len(values)
                    }
            
            if not stats:
                return "No hay columnas numéricas"
            
            output = "Estadísticas:\n"
            for col, s in stats.items():
                output += f"\n{col}:\n"
                output += f"  Min: {s['min']}, Max: {s['max']}, Avg: {s['avg']:.2f}, Count: {s['count']}"
            return output
        
        elif operation == "filter":
            # Filtra por condiciones
            filtered = rows
            for key, value in filters.items():
                if key in rows[0]:
                    filtered = [r for r in filtered if r[key] == str(value)]
            
            return f"Filas filtradas: {len(filtered)}\n" + str(filtered[:5])
        
        else:
            raise ToolException(f"Operación desconocida: {operation}")
    
    except ToolException:
        raise
    except Exception as exc:
        raise ToolException(f"Error analizando CSV: {exc}") from exc


# ============================================================================
# UTILIDADES DE ARCHIVOS
# ============================================================================

def _file_operations(args: dict[str, Any]) -> str:
    """Operaciones avanzadas: copiar, mover, deletar archivos."""
    operation = validate_string_arg(args, "operation", min_length=1, max_length=50)
    path = validate_path_arg(args, "path", required=True)
    
    try:
        target = _safe_resolve_path(path)
        
        if operation == "copy":
            dest = validate_path_arg(args, "destination", required=True)
            dest_path = _safe_resolve_path(dest)
            
            if not target.exists():
                raise ToolException(f"Archivo '{path}' no existe")
            
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file():
                import shutil
                shutil.copy2(target, dest_path)
                return f"Archivo copiado a {dest}"
            else:
                raise ToolException("Solo se pueden copiar archivos, no directorios")
        
        elif operation == "move":
            dest = validate_path_arg(args, "destination", required=True)
            dest_path = _safe_resolve_path(dest)
            
            if not target.exists():
                raise ToolException(f"Archivo '{path}' no existe")
            
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            target.rename(dest_path)
            return f"Archivo movido a {dest}"
        
        elif operation == "delete":
            if not target.exists():
                raise ToolException(f"Archivo '{path}' no existe")
            
            if target.is_file():
                target.unlink()
                return f"Archivo '{path}' eliminado"
            else:
                raise ToolException("Solo se pueden eliminar archivos, no directorios")
        
        elif operation == "info":
            if not target.exists():
                raise ToolException(f"Archivo '{path}' no existe")
            
            stat = target.stat()
            return json.dumps({
                "path": path,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "is_file": target.is_file(),
                "exists": target.exists()
            }, indent=2, ensure_ascii=False)
        
        else:
            raise ToolException(f"Operación desconocida: {operation}")
    
    except (ToolException, SecurityException):
        raise
    except Exception as exc:
        raise ToolException(f"Error en operación de archivo: {exc}") from exc


def _text_processor(args: dict[str, Any]) -> str:
    """Procesa y analiza texto."""
    text = validate_string_arg(args, "text", min_length=1, max_length=50000)
    operation = validate_string_arg(args, "operation", min_length=1, max_length=50)
    
    try:
        if operation == "word_count":
            words = text.split()
            return f"Palabras: {len(words)}\nCaracteres: {len(text)}\nLíneas: {len(text.split(chr(10)))}"
        
        elif operation == "extract_emails":
            pattern = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"
            emails = re.findall(pattern, text)
            return f"Emails encontrados: {len(emails)}\n" + "\n".join(f"- {e}" for e in emails[:20])
        
        elif operation == "extract_urls":
            pattern = r"https?://[^\s]+"
            urls = re.findall(pattern, text)
            return f"URLs encontradas: {len(urls)}\n" + "\n".join(f"- {u}" for u in urls[:20])
        
        elif operation == "extract_numbers":
            pattern = r"-?\d+\.?\d*"
            numbers = re.findall(pattern, text)
            return f"Números encontrados: {len(numbers)}\n" + ", ".join(numbers[:20])
        
        elif operation == "extract_hashtags":
            pattern = r"#\w+"
            tags = re.findall(pattern, text)
            unique = sorted(set(tags))[:20]
            return f"Hashtags encontrados: {len(tags)}\n" + "\n".join(f"- {t}" for t in unique)
        
        elif operation == "summary":
            # Resumen simple: primeras 3 líneas
            lines = [l.strip() for l in text.split("\n") if l.strip()]
            summary = "\n".join(lines[:3])
            return f"Resumen (primeras líneas):\n{summary}"
        
        elif operation == "remove_whitespace":
            cleaned = " ".join(text.split())
            return cleaned
        
        elif operation == "uppercase":
            return text.upper()
        
        elif operation == "lowercase":
            return text.lower()
        
        else:
            raise ToolException(f"Operación desconocida: {operation}")
    
    except Exception as exc:
        raise ToolException(f"Error procesando texto: {exc}") from exc


# ============================================================================
# HERRAMIENTAS DE API/HTTP
# ============================================================================

def _http_request(args: dict[str, Any]) -> str:
    """Realiza requests HTTP seguras."""
    method = validate_string_arg(args, "method", min_length=3, max_length=10).upper()
    url = validate_string_arg(args, "url", min_length=7, max_length=2000)
    headers = args.get("headers", {})
    body = args.get("body", "")
    timeout = validate_int_arg(args, "timeout", default=10, min_value=1, max_value=60)
    
    try:
        _validate_public_http_url(url)
        
        allowed_methods = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"}
        if method not in allowed_methods:
            raise ToolException(f"Método HTTP no permitido: {method}")
        
        # Sanitizar headers
        safe_headers = {}
        for k, v in headers.items():
            if isinstance(k, str) and isinstance(v, str) and len(k) < 100 and len(v) < 500:
                safe_headers[k] = v
        
        # Hacer request
        payload: dict[str, Any] | None = None
        if body:
            try:
                payload = json.loads(body)
            except json.JSONDecodeError as exc:
                raise ToolException(f"Body JSON inválido: {exc}") from exc

        if method == "GET":
            response = requests.get(url, headers=safe_headers, timeout=timeout)
        elif method == "POST":
            response = requests.post(url, json=payload or {}, headers=safe_headers, timeout=timeout)
        elif method == "PUT":
            response = requests.put(url, json=payload or {}, headers=safe_headers, timeout=timeout)
        elif method == "DELETE":
            response = requests.delete(url, headers=safe_headers, timeout=timeout)
        elif method == "PATCH":
            response = requests.patch(url, json=payload or {}, headers=safe_headers, timeout=timeout)
        elif method == "HEAD":
            response = requests.head(url, headers=safe_headers, timeout=timeout)
        
        return json.dumps({
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "body": response.text[:1000]
        }, indent=2, ensure_ascii=False)
    
    except Exception as exc:
        raise ToolException(f"Error en HTTP request: {exc}") from exc


def _webhook_tester(args: dict[str, Any]) -> str:
    """Registra y prueba webhooks."""
    operation = validate_string_arg(args, "operation", min_length=1, max_length=50)

    try:
        webhook_log_path = settings.workspace_path / ".webhooks_log"
        webhook_log_path.mkdir(exist_ok=True)

        if operation in {"test", "register"}:
            webhook_url = validate_string_arg(args, "webhook_url", min_length=7, max_length=2000)
        else:
            webhook_url = ""

        if operation == "test":
            _validate_public_http_url(webhook_url)
            # Envía test al webhook
            test_payload = {
                "event": "test",
                "timestamp": datetime.now().isoformat(),
                "message": "Test webhook"
            }
            
            try:
                response = requests.post(webhook_url, json=test_payload, timeout=10)
                return f"Webhook test enviado. Status: {response.status_code}"
            except Exception as e:
                return f"Error enviando webhook: {e}"
        
        elif operation == "register":
            _validate_public_http_url(webhook_url)
            # Registra un webhook en el log
            log_file = webhook_log_path / "registered.json"
            webhooks = []
            
            if log_file.exists():
                try:
                    webhooks = json.loads(log_file.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    webhooks = []
            
            webhooks.append({
                "url": webhook_url,
                "registered_at": datetime.now().isoformat(),
                "status": "active"
            })
            
            log_file.write_text(json.dumps(webhooks, indent=2, ensure_ascii=False))
            return f"Webhook registrado: {webhook_url}"
        
        elif operation == "list":
            log_file = webhook_log_path / "registered.json"
            if log_file.exists():
                webhooks = json.loads(log_file.read_text())
                return f"Webhooks registrados:\n" + "\n".join(f"- {w['url']}" for w in webhooks)
            return "No hay webhooks registrados"
        
        else:
            raise ToolException(f"Operación desconocida: {operation}")
    
    except Exception as exc:
        raise ToolException(f"Error en webhook tester: {exc}") from exc
