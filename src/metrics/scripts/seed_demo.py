"""Datos de demo para probar el dashboard sin tráfico real."""

from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db import metrics_db


def seed_demo() -> None:
    endpoints = [
        "/api/chat",
        "/api/health",
        "/api/documents",
        "/api/documents/upload",
        "/api/tools",
    ]
    tools = ["calculator", "web_search", "read_pdf", "get_datetime"]

    print("Generando datos de demo (solo respuestas 200)...")
    for _ in range(80):
        metrics_db.add_request(
            endpoint=random.choice(endpoints),
            method=random.choice(["GET", "POST"]),
            status_code=200,
            latency_ms=max(1.0, random.gauss(45, 15)),
        )

    for req in range(20):
        for iteration in range(random.randint(1, 3)):
            metrics_db.add_agent_iteration(
                request_id=f"demo_{req}",
                iteration=iteration + 1,
                tool_name=random.choice(tools),
                tool_latency_ms=max(1.0, random.gauss(25, 10)),
                llm_latency_ms=max(1.0, random.gauss(120, 40)),
                success=True,
            )

    metrics_db.add_llm_health("default", True, latency_ms=85.0)
    metrics_db.add_system_metrics(
        [
            ("cpu_usage_percent", 22.5, "%"),
            ("memory_usage_percent", 48.0, "%"),
            ("pdf_count", 2.0, "files"),
        ]
    )
    print(f"Listo. Base de datos: {metrics_db.db_path}")


if __name__ == "__main__":
    seed_demo()
