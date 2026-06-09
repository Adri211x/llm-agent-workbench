# Metrics - LLM Agent

Dashboard local en **http://127.0.0.1:8002** con SQLite. Se arranca automaticamente con `start.bat` en la raiz del proyecto.

## Arquitectura

El sistema de metricas esta separado en nucleo reutilizable y adaptadores del proyecto.

### Nucleo reutilizable

Copia esta carpeta a otro proyecto si quieres conservar el mismo esqueleto:

```text
src/metrics/core/
|-- app.py          # Factory Flask para dashboard + health + snapshot
|-- collector.py    # Collector parametrizable por DB, API URL y rutas
|-- db.py           # SQLite, WAL, snapshots y queries
`-- routes.py       # Factory de blueprint para la API de metricas
```

El nucleo no importa `config.py` ni crea singletons globales. Recibe la base de datos, rutas, URL de API, intervalos y directorios desde fuera.

### Adaptadores de este proyecto

Estos ficheros conectan el nucleo con la configuracion real del proyecto:

```text
src/metrics/
|-- app.py
|-- collector.py
|-- config.py
|-- db.py
`-- routes/metrics_api.py
```

Para moverlo a otro proyecto, conserva `src/metrics/core/` y reescribe estos adaptadores con los paths, variables de entorno y endpoints nuevos.

## Que captura

| Fuente | Datos |
|--------|-------|
| **API** (`metrics_bridge`) | Requests, latencias, agent loop, seguridad |
| **Collector** (cada 60 s) | CPU, RAM, disco, PDFs, health LLM |

## Arranque

```bat
start.bat
```

Abre chat (`:8000`), logs (`:8001`) y metricas (`:8002`).

Arranque manual (solo metricas):

```bash
cd src\metrics
python app.py
```

## API

| Endpoint | Descripcion |
|----------|-------------|
| `GET /` | Dashboard |
| `GET /api/dashboard-data?hours_back=24` | Snapshot completo (1 query DB) |
| `GET /api/metrics/requests` | Metricas de requests |
| `GET /api/metrics/agent` | Iteraciones del agente |
| `GET /api/metrics/llm` | Salud LLM |
| `GET /api/metrics/system` | CPU, RAM, disco |
| `GET /health` | Health check |
| `POST /api/metrics/cleanup?days_to_keep=30` | Purga datos antiguos |

## Configuracion (env)

```env
METRICS_PORT=8002
METRICS_API_URL=http://127.0.0.1:8000
METRICS_COLLECTION_INTERVAL=60
METRICS_DATA_RETENTION_DAYS=30
METRICS_CLEANUP_EVERY_CYCLES=60
```

## Datos de demo

```bash
python scripts/seed_demo.py
```

## Estructura

```
src/metrics/
|-- core/               # Esqueleto reutilizable
|-- app.py              # Adaptador Flask + dashboard
|-- config.py           # Adaptador de variables de entorno
|-- db.py               # Adaptador DB_PATH -> MetricsDB
|-- collector.py        # Adaptador collector -> API/rutas reales
|-- routes/metrics_api.py # Adaptador blueprint
|-- static/             # UI
|-- scripts/
`-- tests/
data/metrics/metrics.db # Auto-creada en la raiz del proyecto
```

## Integracion con la API

Ya integrado via `src/backend/app/metrics_bridge.py`; no requiere middleware manual.
