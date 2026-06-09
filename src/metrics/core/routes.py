"""Reusable Flask blueprint factory for metrics APIs."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from .db import MetricsDB


def create_metrics_blueprint(
    metrics_db: MetricsDB,
    *,
    url_prefix: str = "/api/metrics",
) -> Blueprint:
    metrics_bp = Blueprint("metrics", __name__, url_prefix=url_prefix)

    def _hours_back() -> int:
        return request.args.get("hours_back", 24, type=int)

    @metrics_bp.route("/requests", methods=["GET"])
    def get_requests_metrics():
        try:
            endpoint = request.args.get("endpoint")
            hours = _hours_back()
            return jsonify(
                {
                    "overall": metrics_db.get_request_stats(endpoint=endpoint, hours_back=hours),
                    "by_endpoint": metrics_db.get_endpoint_breakdown(hours_back=hours),
                }
            )
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @metrics_bp.route("/agent", methods=["GET"])
    def get_agent_metrics():
        try:
            return jsonify(metrics_db.get_agent_stats(hours_back=_hours_back()))
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @metrics_bp.route("/llm", methods=["GET"])
    def get_llm_metrics():
        try:
            return jsonify(metrics_db.get_llm_health(hours_back=_hours_back()))
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @metrics_bp.route("/security", methods=["GET"])
    def get_security_metrics():
        try:
            return jsonify({"summary": metrics_db.get_security_summary(hours_back=_hours_back())})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @metrics_bp.route("/system", methods=["GET"])
    def get_system_metrics():
        try:
            return jsonify(metrics_db.get_system_metrics(hours_back=_hours_back()))
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @metrics_bp.route("/cleanup", methods=["POST"])
    def cleanup_old_data():
        days = request.args.get("days_to_keep", 30, type=int)
        try:
            metrics_db.cleanup_old_data(days_to_keep=days)
            return jsonify({"message": f"Cleanup completed, keeping {days} days"})
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    return metrics_bp
