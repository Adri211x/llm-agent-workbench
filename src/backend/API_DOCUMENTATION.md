# 🔒 LLM Agent API - Documentación Completa

## Seguridad

### Autenticación
- **Obligatoria para**: `/api/chat`, `/api/documents/upload`, `/api/documents/{filename}`
- **Método**: Header `X-API-Key`
- **Configuración**: Variable de entorno `API_KEY` en `.env`

```bash
# Ejemplo de request con autenticación
curl -X POST http://localhost:8000/api/chat \
  -H "X-API-Key: your-api-key" \
  -H "Content-Type: application/json" \
  -d '{"message": "hola"}'
```

### Rate Limiting
- **Backend**: SlowAPI (toggle global vía `RATE_LIMIT_ENABLED`)
- **Activo por defecto**: `RATE_LIMIT_ENABLED=true` → 100 requests / 60 segundos
- **Desactivar**: `RATE_LIMIT_ENABLED=false` (recomendado en tests intensivos)
- **Ajustar**: `RATE_LIMIT_REQUESTS` y `RATE_LIMIT_PERIOD`

### CORS
- **Orígenes permitidos**: Configurables en `cors_origins` (CSV)
- **Métodos**: GET, POST, DELETE, OPTIONS
- **Headers**: Todos permitidos

## Endpoints

### 🏥 Health Check (Público)
```http
GET /api/health
```
**Response:**
```json
{
  "status": "ok|degraded",
  "llm_reachable": true,
  "llm_model": "llama3.2",
  "tools_count": 8,
  "server_boot_id": "a1b2c3...",
  "agent_version": "4"
}
```

- `server_boot_id`: identificador único del arranque del servidor (cambia en cada reinicio; útil para detectar reloads desde el frontend).
- `agent_version`: versión de la lógica del agente (se incrementa cuando cambian prompts o atajos).

### 🛠️ Listar Herramientas (Público)
```http
GET /api/tools
```
**Response:**
```json
[
  {
    "name": "calculator",
    "description": "Evalúa expresiones matemáticas...",
    "parameters": {...}
  }
]
```

### 📄 Listar Documentos (Público)
```http
GET /api/documents
```

### 📤 Subir PDF (Autenticado)
```http
POST /api/documents/upload
X-API-Key: <key>
Content-Type: multipart/form-data

file: <file.pdf>
```

**Validaciones:**
- Solo archivos PDF
- Máximo 25 MB (configurable)
- Detecta y rechaza PDFs malformados

### 🗑️ Eliminar Documento (Autenticado)
```http
DELETE /api/documents/{filename}
X-API-Key: <key>
```

### 💬 Chat con Agente (Autenticado)
```http
POST /api/chat
X-API-Key: <key>
Content-Type: application/json

{
  "message": "¿Cuál es la capital de Francia?",
  "history": [...],
  "system_prompt": "Eres un asistente útil..."
}
```

**Response:**
```json
{
  "reply": "La capital de Francia es París.",
  "tool_calls": [
    {
      "name": "calculator",
      "arguments": {"expression": "2+2"},
      "result": "4"
    }
  ],
  "iterations": 1
}
```

## Herramientas Disponibles

### 1. Calculator
Evalúa expresiones matemáticas seguramente (AST-based)

**Arguments:**
- `expression` (string, required): Ej: `"sqrt(16) + 2"`

### 2. Get DateTime
Retorna fecha/hora actual en UTC

**Arguments:**
- `timezone` (string, optional): Zona horaria para mostrar

### 3. Read File
Lee contenido de archivos en el workspace

**Arguments:**
- `path` (string, required): Ruta relativa
- **Máximo**: 8000 caracteres (se trunca)

### 4. Write File
Escribe o crea archivos en el workspace

**Arguments:**
- `path` (string, required): Ruta relativa
- `content` (string, required): Contenido a escribir

### 5. List Directory
Lista archivos y carpetas

**Arguments:**
- `path` (string, optional): Ruta relativa. Default: `.`

### 6. List PDFs
Lista los PDFs disponibles en el workspace (`workspace/pdfs/`).

**Arguments:** ninguno.

### 7. Read PDF
Extrae texto de PDFs subidos

**Arguments:**
- `filename` (string, required): Nombre del PDF
- `page_start` (integer, optional): Primera página (1-indexed)
- `page_end` (integer, optional): Última página (inclusive)

### 8. Web Search
Busca información en internet (DuckDuckGo)

**Arguments:**
- `query` (string, required): Término de búsqueda

## Configuración (.env)

```env
# Seguridad
API_KEY=your-secure-key-123
CORS_ORIGINS=http://localhost:3000,http://localhost:8000
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS=100
RATE_LIMIT_PERIOD=60

# LLM
LLM_BASE_URL=http://localhost:11434
LLM_MODEL=llama3.2
LLM_API_KEY=
LLM_TIMEOUT=60
LLM_MAX_RETRIES=3

# Workspace
WORKSPACE_DIR=./workspace
MAX_AGENT_ITERATIONS=10
MAX_UPLOAD_MB=25

# Logging
LOG_MAX_BYTES=10485760
LOG_BACKUP_COUNT=5
```

## Manejo de Errores

### Códigos de Error

| Código | Significado |
|--------|-------------|
| 400 | Solicitud inválida (validación fallida) |
| 401 | Falta API key |
| 403 | API key inválida |
| 404 | Recurso no encontrado |
| 413 | Archivo demasiado grande |
| 429 | Rate limit excedido |
| 500 | Error interno del servidor |
| 502 | Error del agente |
| 503 | LLM no disponible |

### Ejemplo de Respuesta de Error

```json
{
  "detail": "API key inválida"
}
```

## Ejemplos de Uso

### Python
```python
import requests

BASE_URL = "http://localhost:8000"
API_KEY = "your-api-key"

headers = {"X-API-Key": API_KEY}

# Chat
response = requests.post(
    f"{BASE_URL}/api/chat",
    json={"message": "¿Cuánto es 2+2?"},
    headers=headers,
)
print(response.json())

# Upload PDF
with open("documento.pdf", "rb") as f:
    files = {"file": f}
    response = requests.post(
        f"{BASE_URL}/api/documents/upload",
        files=files,
        headers=headers,
    )
```

### JavaScript
```javascript
const API_KEY = "your-api-key";
const BASE_URL = "http://localhost:8000";

async function chat(message) {
  const response = await fetch(`${BASE_URL}/api/chat`, {
    method: "POST",
    headers: {
      "X-API-Key": API_KEY,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ message }),
  });
  return response.json();
}
```

## Logs y Monitoreo

### Acceso a Logs
- **Backend**: `logs/back/system.log`
- **Frontend**: `logs/front/frontend.log`
- **Interfaz Web**: http://localhost:8001
- **WebSocket en Vivo**: `ws://localhost:8001/ws/logs`

### Categorías de Log
- `system`: Eventos del sistema
- `api`: Requests/responses HTTP
- `agent`: Ejecución del agente
- `llm`: Llamadas al LLM
- `tool`: Ejecución de herramientas
- `document`: Operaciones con documentos

## Mejores Prácticas

1. **Cambiar API key en producción**: No uses el default
2. **HTTPS**: Usa siempre HTTPS en producción
3. **Rate limiting**: Ajusta según tus necesidades
4. **Timeouts**: Aumenta si trabajas con LLMs lentos
5. **Logs**: Monitorea regularmente para detectar issues
6. **Workspace**: Asegura permisos de archivo en la ruta configurada

## Troubleshooting

### Error: "LLM no alcanzable"
- Verifica que el servidor LLM esté corriendo
- Comprueba `LLM_BASE_URL` en config
- Revisa conectividad de red

### Error: "Rate limit exceeded"
- Aumenta `RATE_LIMIT_REQUESTS` o `RATE_LIMIT_PERIOD`
- O deshabilita con `RATE_LIMIT_ENABLED=false`

### PDFs no se leen correctamente
- Verifica que sean PDFs válidos
- Revisa tamaño < 25 MB
- Usa `page_start`/`page_end` para PDFs grandes
