"""Project entrypoint for the reusable metrics dashboard."""

from __future__ import annotations

import logging
from pathlib import Path

import config
from collector import collector
from core.app import create_metrics_app
from db import metrics_db
from routes.metrics_api import metrics_bp

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = create_metrics_app(
    metrics_db=metrics_db,
    metrics_blueprint=metrics_bp,
    static_dir=STATIC_DIR,
)


def main() -> None:
    collector.start_periodic_collection(interval_seconds=config.COLLECTION_INTERVAL)
    logger.info("Metrics dashboard on http://%s:%s", config.METRICS_HOST, config.METRICS_PORT)
    app.run(host=config.METRICS_HOST, port=config.METRICS_PORT, debug=False, threaded=True)


if __name__ == "__main__":
    main()
