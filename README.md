# LLM Agent Workbench

Aplicación para trabajar con LLMs mediante una API local con agente, herramientas, subida de PDFs y monitor de logs en tiempo real.

## Arquitectura

```
┌─────────────┐     HTTP      ┌──────────────────┐     HTTP      ┌─────────────────┐
│  Frontend   │ ────────────► │  FastAPI Agent   │ ────────────► │ LLM OpenAI-     │
│  (Chat UI)  │ ◄──────────── │  + Tools         │ ◄──────────── │ compatible      │
│  :8000      │               │  :8000           │               │ (Groq/Ollama…)  │
└─────────────┘               └────────┬─────────┘               └─────────────────┘
                                       │
                                       │ logs
                                       ▼
                              ┌──────────────────┐
                              │  Monitor Logs    │
                              │  :8001           │
                              └──────────────────┘
```

## Características

- Chat web con historial de conversación
- Agente con bucle de tool calling (hasta 10 iteraciones por petición)
- Atajos deterministas para saludos y preguntas sobre PDFs (sin gastar tokens)
- 8 herramientas integradas (cálculo, archivos, PDFs, búsqueda web, etc.)
- Subida de PDFs desde el navegador
- Cliente LLM unificado vía protocolo OpenAI-compatible
- Recuperación automática de formatos de tool calling de Groq
- Monitor de logs en puerto separado con filtros y WebSocket
- Suite de tests automatizados con cobertura

## Requisitos

- Python 3.11+
- Windows (scripts `start.bat` / `check.bat`) o entorno equivalente
- Un proveedor LLM OpenAI-compatible: [Groq](https://groq.com), [Ollama](https://ollama.com), OpenAI, LM Studio, vLLM, etc.

## Instalación

### Opción rápida (Windows)

Doble clic en `start.bat`. Crea el entorno virtual, instala dependencias y arranca ambos servicios.

### Manual

```powershell
cd src\backend
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

Edita `src/backend/.env` con tu proveedor LLM y clave API.

## Configuración (`.env`)

Copia `src/backend/.env.example` a `src/backend/.env` y ajusta. Variables relevantes:

```env
# API OpenAI-compatible
LLM_BASE_URL=https://api.groq.com/openai
LLM_MODEL=llama-3.3-70b-versatile
LLM_API_KEY=gsk_...

# Workspace y PDFs
WORKSPACE_DIR=./workspace
MAX_AGENT_ITERATIONS=10
MAX_UPLOAD_MB=25

# Servidor
API_HOST=0.0.0.0
API_PORT=8000
LOG_PORT=8001
API_KEY=                   # Si vacía, los endpoints no exigen X-API-Key

# Rate limiting (poner false en dev intensivo o tests)
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS=100
RATE_LIMIT_PERIOD=60
```

## Inicio

| Script | Descripción |
|--------|-------------|
| `start.bat` | Arranca la API (`:8000`) y el monitor de logs (`:8001`) |
| `check.bat` | Ejecuta verificación completa del proyecto |

Manualmente:

```powershell
cd src\backend
.venv\Scripts\activate

# Monitor de logs
uvicorn log_ui.backend.log_viewer:app --host 0.0.0.0 --port 8001 --reload

# API principal (otra terminal)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

| Servicio | URL |
|----------|-----|
| Chat / API | http://localhost:8000 |
| Documentación API | http://localhost:8000/docs |
| Monitor de logs | http://localhost:8001 |

## API

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/health` | Estado del servidor y conexión LLM |
| GET | `/api/tools` | Lista de herramientas disponibles |
| POST | `/api/chat` | Enviar mensaje al agente |
| GET | `/api/documents` | Listar PDFs subidos |
| POST | `/api/documents/upload` | Subir PDF (multipart) |
| DELETE | `/api/documents/{filename}` | Eliminar PDF |

### Ejemplo de chat

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/chat -Method POST `
  -ContentType "application/json" `
  -Body '{"message": "¿Cuánto es 15% de 840?"}'
```

### Ejemplo de subida de PDF

```powershell
curl -X POST http://localhost:8000/api/documents/upload -F "file=@informe.pdf"
```

## Herramientas del agente

| Tool | Descripción |
|------|-------------|
| `calculator` | Expresiones matemáticas seguras (AST sandbox) |
| `get_datetime` | Fecha y hora actual (zona horaria configurable) |
| `read_file` | Leer archivos de texto del workspace |
| `write_file` | Escribir archivos en el workspace |
| `list_directory` | Listar carpetas y archivos del workspace |
| `list_pdfs` | Listar PDFs subidos al workspace |
| `read_pdf` | Extraer texto de PDFs subidos (con rangos de páginas) |
| `web_search` | Búsqueda web vía DuckDuckGo |

Los archivos del agente viven en `workspace/`. Los PDFs se guardan en `workspace/pdfs/`.

## PDFs

1. En la UI, pulsa **Subir PDF** en el panel izquierdo.
2. Pregunta al agente sobre el documento: *"Resume el PDF informe.pdf"* o *"Lee las páginas 1-3 de contrato.pdf"*.

Límite de subida configurable con `MAX_UPLOAD_MB` (por defecto 25 MB).

## Proveedores LLM

La app usa el SDK oficial de OpenAI apuntando a `/v1/chat/completions`.

| Proveedor | `LLM_BASE_URL` | `LLM_API_KEY` | Modelo ejemplo |
|-----------|----------------|---------------|----------------|
| **Groq** | `https://api.groq.com/openai` | `gsk_...` | `llama-3.3-70b-versatile` |
| **Ollama** | `http://localhost:11434` | (vacío) | `llama3.2` |
| **OpenAI** | `https://api.openai.com` | `sk-...` | `gpt-4o-mini` |
| **LM Studio** | `http://localhost:1234` | (vacío) | el que cargues |
| **vLLM** | `http://localhost:8000` | (vacío) | tu modelo |

Modelos recomendados con tool calling: `gpt-4o-mini`, `llama-3.3-70b-versatile`, `llama3.2`, `qwen2.5`.

## Monitor de logs

Panel independiente en **http://localhost:8001** que registra:

- Peticiones HTTP (método, ruta, status, duración)
- Chat del agente (mensajes, iteraciones, tools usadas)
- Llamadas al LLM y recuperaciones de formatos Groq
- Ejecución de herramientas
- Subida y eliminación de PDFs
- Errores del sistema

Funciones del panel: filtros por nivel/categoría, búsqueda, pausa, limpieza y actualización en tiempo real vía WebSocket.

Los logs del backend persisten en `logs/back/system.log`; los errores del navegador se guardan en `logs/front/frontend.log`.

## Verificación y tests

```powershell
# Verificación completa
check.bat

# Solo tests (136)
cd src\backend
.venv\Scripts\pytest tests/ -v

# Con cobertura (mínimo 75%)
cd src\backend
.venv\Scripts\python scripts\verify.py --with-coverage
```

El script `scripts/verify.py` comprueba:

- Estructura del proyecto
- Imports de todos los módulos
- Suite completa de pytest
- Smoke test de la API

### Tests incluidos

| Archivo | Contenido |
|---------|-----------|
| `test_api.py` | Endpoints REST, autenticación, rate limiting, errores |
| `test_agent.py` | Bucle del agente, atajos deterministas, sanitización |
| `test_tools.py` / `test_tools_all_inputs.py` | Herramientas, schemas y matriz de entradas |
| `test_registry_extra.py` | Casos límite del registro de herramientas |
| `test_llm_client.py` | Cliente LLM, parsers y recuperación de formatos Groq |
| `test_documents.py` | Servicio de PDFs (upload, listado, extracción) |
| `test_logging.py` / `test_log_viewer.py` | Hub y monitor de logs |
| `test_request_logging.py` | Middleware de logging HTTP |
| `test_error_handling.py` | Seguridad, validadores y manejo de errores |
| `test_config.py` | Configuración |
| `test_dev_utils.py` | Utilidades de arranque (puertos, logs) |

## Estructura del proyecto

```
llm-agent-workbench/
|-- start.bat                 # Arranque de API + logs + metricas
|-- check.bat                 # Verificacion del proyecto
|-- src/
|   |-- backend/              # API FastAPI, agente, tests y scripts
|   |-- frontend/             # UI del chat
|   |-- log_ui/
|   |   |-- backend/          # Servidor, hub y limpieza de logs
|   |   `-- frontend/         # Interfaz del monitor de logs
|   `-- metrics/              # Dashboard de metricas
|-- logs/
|   |-- back/                 # system.log y rotaciones del backend
|   `-- front/                # frontend.log de errores del navegador
|-- data/
|   `-- metrics/              # metrics.db y ficheros SQLite auxiliares
`-- workspace/                # Archivos del agente y PDFs subidos
```

## Dependencias principales

- **FastAPI** + **Uvicorn** — API HTTP
- **OpenAI SDK** — cliente LLM unificado
- **pypdf** — extracción de texto de PDFs
- **pytest** + **pytest-cov** — tests y cobertura
