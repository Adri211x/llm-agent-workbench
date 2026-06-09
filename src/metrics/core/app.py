"""Reusable Flask dashboard app factory for metrics."""

from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from .db import MetricsDB

logger = logging.getLogger(__name__)


def create_metrics_app(
    *,
    metrics_db: MetricsDB,
    metrics_blueprint,
    static_dir: Path,
    cors_origins: str = "*",
) -> Flask:
    app = Flask(__name__, static_folder=str(static_dir), static_url_path="/static")
    CORS(app, resources={r"/api/*": {"origins": cors_origins}})
    app.register_blueprint(metrics_blueprint)

    @app.route("/", methods=["GET"])
    def dashboard():
        return send_from_directory(static_dir, "index.html")

    @app.route("/api/dashboard-data", methods=["GET"])
    def get_dashboard_data():
        hours_back = request.args.get("hours_back", 24, type=int)
        try:
            return jsonify(metrics_db.get_dashboard_snapshot(hours_back=hours_back))
        except Exception as exc:
            logger.error("Dashboard data error: %s", exc)
            return jsonify({"error": str(exc)}), 500

    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok"})

    return app
