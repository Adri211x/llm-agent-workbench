# Log UI Architecture

The log system is split into a reusable core and project adapters.

## Reusable Core

Copy this folder to another project when you want the same log skeleton:

```text
src/log_ui/core/
|-- log_files.py      # File cleanup/truncate helpers
|-- logging_hub.py    # JSONL log hub, rotation, in-memory buffer
`-- viewer.py         # FastAPI log viewer factory
```

The core receives its paths, limits, callbacks, and UI directory from the outside. It does not import `app.config`, backend modules, or project settings.

## Project Adapters

These files connect the reusable core to this project:

```text
src/log_ui/backend/
|-- log_files.py      # Uses app.config.settings paths
|-- logging_hub.py    # Builds LogHubConfig for this app
`-- log_viewer.py     # Wires FastAPI viewer to frontend and API clear endpoint
```

When porting logs to another project, keep `src/log_ui/core/` and rewrite the adapter layer with the new project's config, paths, categories, and clear-log callbacks.

## Runtime Data

Runtime log files live outside the source code:

```text
logs/back/
logs/front/
```
