# Documentación del Proyecto - LLM Agent Workbench

## Descripción general

API local con un **agente conversacional** que usa un LLM OpenAI-compatible (Groq, Ollama, OpenAI, etc.), ejecuta **8 herramientas**, gestiona **PDFs** y expone un **monitor de logs** en tiempo real.

Componentes:

| Componente | Puerto | Descripción |
|------------|--------|-------------|
| **Frontend** (chat) | 8000 | Interfaz web servida por la API |
| **API principal** | 8000 | FastAPI + agente + documentos |
| **Monitor de logs** | 8001 | Panel independiente con WebSocket |

Capacidades destacadas:

- Bucle de tool calling (hasta 10 iteraciones por petición)
- Atajos deterministas para saludos y preguntas sobre capacidad PDF (sin llamar al LLM)
- Autenticación opcional por API key
- Rate limiting configurable (`RATE_LIMIT_ENABLED`)
- Recuperación de formatos de tool calling de Groq
- Limpieza robusta de logs en Windows (al cerrar sesión o desde el monitor)

---

## Estructura del proyecto

```
llm-agent-workbench/
├── start.bat                 # Arranque: venv, deps, frontend, run_dev.py
├── check.bat                 # Verificación completa (verify.py + tests)
├── DOCUMENTACION.md          # Este documento
├── README.md                 # Guía rápida de uso
├── src/
│   ├── frontend/             # UI del chat
│   ├── build_index.py        # Genera index.html embebido
│   ├── index.html
│   ├── app.js
│   └── style.css
│   ├── backend/
    ├── .env / .env.example
    ├── requirements.txt
    ├── pytest.ini
    ├── API_DOCUMENTATION.md  # Referencia detallada de la API REST
    ├── scripts/
    │   ├── run_dev.py        # Arranca API + monitor en una consola
    │   ├── dev_utils.py      # Puertos y limpieza de logs (CLI)
    │   └── verify.py         # Verificación automatizada
    ├── log_ui/               # UI del monitor de logs (:8001)
    ├── tests/                # Suite pytest (~250 tests)
    ├── workspace/            # Sandbox del agente
    │   ├── pdfs/             # PDFs subidos
    │   └── logs/             # system.log (+ rotaciones)
    └── app/
        ├── main.py           # API principal
        ├── log_viewer.py     # Monitor de logs
        ├── config.py
        ├── logging_hub.py    # Hub de logging (writer)
        ├── log_files.py      # Borrado de logs en disco (sin abrir handlers)
        ├── exceptions.py
        ├── validators.py
        ├── agent/
        │   ├── loop.py
        │   └── tools/registry.py
        ├── llm/client.py
        ├── middleware/request_logging.py
        ├── models/schemas.py
        └── services/documents.py
```

> El workspace vive en `workspace/`, fuera de `src`, porque son datos de trabajo y no código.

---

## Backend (`src/backend/app/`)

### Archivos principales

| Archivo | Función |
|---------|---------|
| **main.py** | API FastAPI: chat, documentos, health, tools, limpieza de logs. Singleton del agente, rate limiting, CORS, autenticación |
| **config.py** | Settings desde `.env` (Pydantic). Por defecto `API_HOST=127.0.0.1` |
| **logging_hub.py** | `LogHub`: buffer en memoria + `RotatingFileHandler`. Solo el proceso API escribe al fichero |
| **log_files.py** | Limpieza de `system.log*` en disco (`unlink` → `rename` → `truncate`). Usado por shutdown y monitor |
| **log_viewer.py** | App FastAPI del monitor (`:8001`). `LogHub(writer=False)` solo lectura; limpiar coordina con la API |
| **exceptions.py** | Jerarquía de excepciones (`LLMException`, `ToolException`, etc.) |
| **validators.py** | Validación de argumentos de herramientas |

### Agente (`agent/`)

| Archivo | Función |
|---------|---------|
| **loop.py** | Bucle del agente: prompt dinámico, selección de tools, atajos (saludo / “¿puedo subir PDF?”), sanitización de respuestas |
| **tools/registry.py** | Registro y ejecución de las 8 herramientas |

### Otros módulos

| Ruta | Función |
|------|---------|
| **llm/client.py** | Cliente OpenAI-compatible con reintentos y parsers de tool calls (incl. Groq) |
| **services/documents.py** | Upload, listado, lectura y borrado de PDFs |
| **middleware/request_logging.py** | Log de cada petición HTTP |
| **models/schemas.py** | Modelos Pydantic (ChatRequest, HealthResponse con `agent_version`, etc.) |

---

## Frontend (`src/frontend/`)

| Archivo | Función |
|---------|---------|
| **build_index.py** | Genera `index.html` antes de cada arranque (`start.bat`) |
| **index.html** | Estructura del chat |
| **app.js** | Lógica del chat, subida de PDFs, health check (muestra `agent_version`) |
| **style.css** | Estilos |

Monitor de logs: `src/log_ui/frontend/` para la UI y `src/log_ui/backend/` para servidor, hub y limpieza.

---

## Scripts (`src/backend/scripts/`)

| Script | Función |
|--------|---------|
| **run_dev.py** | Arranca uvicorn (API + monitor), abre navegador, espera tecla, cierra con shutdown limpio y borra logs |
| **dev_utils.py** | CLI: `kill-ports`, `clear-logs`, `kill-and-clear`. Detección de puertos con `socket.bind()` real |
| **verify.py** | Comprueba estructura, imports, pytest y smoke test |

### Arranque con `start.bat`

1. Activa/crea `.venv` e instala dependencias
2. Copia `.env.example` → `.env` si no existe
3. Genera `src/frontend/index.html`
4. Ejecuta `python scripts/run_dev.py`

**No** limpia logs al iniciar. La limpieza ocurre **al cerrar** (pulsar una tecla en la consola).

### Cierre con `run_dev.py`

1. `POST /api/logs/clear` → cierra el handler del proceso API
2. `CTRL_BREAK` a uvicorn (cierre ordenado)
3. Mata huérfanos y libera puertos
4. `dev_utils.py clear-logs` en subproceso aparte

### Puertos en Windows

- Por defecto escucha en **`127.0.0.1`** (evita conflictos con sockets fantasma en `0.0.0.0` / Hyper-V).
- Si `.env` tiene `API_HOST=0.0.0.0` bloqueado, `run_dev.py` hace **auto-fallback** a `127.0.0.1` con aviso.

---

## Herramientas del agente (8)

| Tool | Descripción |
|------|-------------|
| `calculator` | Expresiones matemáticas (sandbox AST) |
| `get_datetime` | Fecha/hora (zona horaria configurable) |
| `read_file` | Leer archivos de texto del workspace |
| `write_file` | Escribir archivos en el workspace |
| `list_directory` | Listar carpetas y archivos |
| `list_pdfs` | Listar PDFs subidos |
| `read_pdf` | Extraer texto de PDFs (rangos de páginas) |
| `web_search` | Búsqueda web (DuckDuckGo) |

---

## Endpoints de la API (`:8000`)

| Método | Endpoint | Auth | Función |
|--------|----------|------|---------|
| GET | `/` | No | Interfaz web del chat |
| GET | `/api/health` | No | Estado, LLM, `tools_count`, `server_boot_id`, `agent_version` |
| GET | `/api/tools` | No | Lista de herramientas |
| GET | `/api/documents` | No | PDFs subidos |
| POST | `/api/chat` | Sí* | Mensaje al agente |
| POST | `/api/documents/upload` | Sí* | Subir PDF |
| DELETE | `/api/documents/{filename}` | Sí* | Eliminar PDF |
| POST | `/api/logs/clear` | No | Limpiar logs (cierra handler del proceso API) |

\* Requiere header `X-API-Key` si `API_KEY` está definida en `.env`. Si `API_KEY` está vacía, no se exige.

### Monitor de logs (`:8001`)

| Método | Endpoint | Función |
|--------|----------|---------|
| GET | `/` | Dashboard |
| GET | `/api/logs` | Últimos logs del fichero |
| POST | `/api/logs/clear` | Limpia vía API principal + disco |
| WS | `/ws/logs` | Stream en tiempo real |

---

## Configuración (`.env`)

Copiar `src/backend/.env.example` → `src/backend/.env`.

| Variable | Descripción | Default |
|----------|-------------|---------|
| `API_HOST` | Host de bind (`127.0.0.1` recomendado en Windows) | `127.0.0.1` |
| `API_PORT` | Puerto API | `8000` |
| `LOG_PORT` | Puerto monitor | `8001` |
| `API_KEY` | Clave; vacía = sin auth | — |
| `CORS_ORIGINS` | Orígenes CORS (CSV) | localhost |
| `LLM_BASE_URL` | URL OpenAI-compatible | Groq/Ollama |
| `LLM_MODEL` | Modelo | `llama3.2` |
| `LLM_API_KEY` | Clave del proveedor | — |
| `LLM_TIMEOUT` | Timeout chat (s) | `60` |
| `LLM_HEALTH_TIMEOUT` | Timeout health (s) | `5` |
| `LLM_MAX_RETRIES` | Reintentos LLM | `3` |
| `LLM_RETRY_DELAY` | Delay entre reintentos | `1.0` |
| `WORKSPACE_DIR` | Carpeta sandbox | `./workspace` |
| `MAX_AGENT_ITERATIONS` | Máx. iteraciones agente | `10` |
| `MAX_UPLOAD_MB` | Tamaño máx. PDF | `25` |
| `RATE_LIMIT_ENABLED` | Activar rate limiting | `true` |
| `RATE_LIMIT_REQUESTS` | Peticiones permitidas | `100` |
| `RATE_LIMIT_PERIOD` | Ventana (segundos) | `60` |
| `LOG_MAX_BYTES` | Tamaño máx. log antes de rotar | `10485760` |
| `LOG_BACKUP_COUNT` | Rotaciones conservadas | `5` |

---

## Flujo de ejecución

```
start.bat
  → venv + pip install
  → build_index.py
  → run_dev.py
       → libera puertos (bind real + kill uvicorn)
       → auto-fallback 127.0.0.1 si 0.0.0.0 bloqueado
       → uvicorn log_viewer (:8001, silencioso)
       → uvicorn main (:8000)
       → espera /api/health → abre navegador
       → [usuario usa la app]
       → tecla → clear logs → shutdown → dev_utils clear-logs
```

Flujo de un mensaje de chat:

```
Frontend POST /api/chat
  → auth + rate limit
  → AgentLoop.run()
       → atajo (saludo / PDF capability) O
       → bucle LLM + tools
  → logging_hub → system.log
  → ChatResponse al frontend
```

---

## Logging

- **Writer único backend**: solo el proceso API (`main.py`) escribe en `logs/back/system.log`.
- **Logs frontend**: errores del navegador en `logs/front/frontend.log`.
- **Monitor**: lee el mismo fichero; no abre handler de escritura.
- **Limpiar desde el monitor**: llama a `POST /api/logs/clear` en la API y vacía rotaciones en disco.
- **Limpiar al cerrar**: `run_dev.py` + `dev_utils.py clear-logs` (estrategia unlink/rename/truncate para locks de Windows/SearchIndexer).
- **Versión del agente**: constante `AGENT_VERSION` en `main.py`; visible en `/api/health` y en la UI del chat.

Categorías de log: `system`, `api`, `agent`, `llm`, `tool`, `document`.

---

## Tests (`src/backend/tests/`)

Ejecutar desde `src/backend/`:

```powershell
.venv\Scripts\pytest tests/ -v
```

| Archivo | Contenido |
|---------|-----------|
| `test_api.py` | Endpoints, auth, rate limit, clear logs, errores |
| `test_agent.py` | Bucle, atajos, prompts, sanitización |
| `test_llm_client.py` | Cliente LLM y parsers Groq |
| `test_documents.py` | Servicio PDF |
| `test_logging.py` / `test_log_files.py` | Hub y borrado en disco |
| `test_log_viewer.py` | Monitor y WebSocket |
| `test_dev_utils.py` | Puertos y clear-logs CLI |
| `test_tools.py` / `test_tools_all_inputs.py` | Herramientas |
| `test_registry_extra.py` | Casos límite del registry |
| `test_error_handling.py` | Seguridad y validadores |
| `test_config.py` / `test_request_logging.py` | Config y middleware |

Verificación completa: `check.bat` o `python scripts/verify.py`.

---

## Dependencias principales

- **FastAPI** + **Uvicorn** — API HTTP
- **OpenAI SDK** — cliente LLM unificado
- **slowapi** — rate limiting
- **pypdf** — PDFs
- **pytest** + **pytest-cov** — tests

---

## Notas importantes

1. **Logs**: se limpian al **cerrar** `start.bat` (tecla en consola) o con **Limpiar** en el monitor (`:8001`), no al arrancar.
2. **PDFs**: se borran del workspace en cada **startup** de la API (`clear_all_pdfs`).
3. **Sin `--reload`**: `run_dev.py` arranca uvicorn sin recarga automática (evita procesos huérfanos en Windows).
4. **Documentación API detallada**: ver `src/backend/API_DOCUMENTATION.md`.
5. **Health check**: incluye `agent_version` (lógica del agente) y `server_boot_id` (reinicio del servidor).

---

**Última actualización**: Mayo 2026
