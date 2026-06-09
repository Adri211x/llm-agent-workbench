"""Project adapter for reusable metrics REST routes."""

from core.routes import create_metrics_blueprint
from db import metrics_db

metrics_bp = create_metrics_blueprint(metrics_db)
