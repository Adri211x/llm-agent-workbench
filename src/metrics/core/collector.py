"""Recopilador periódico: salud LLM, recursos del sistema y PDFs."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil

from .db import MetricsDB

logger = logging.getLogger(__name__)


def _tree_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _, files in os.walk(path):
        root_path = Path(root)
        for name in files:
            try:
                total += (root_path / name).stat().st_size
            except OSError:
                continue
    return total


def _files_size_bytes(path: Path, pattern: str = "*") -> int:
    if not path.is_dir():
        return 0
    total = 0
    for entry in path.glob(pattern):
        if entry.is_file():
            try:
                total += entry.stat().st_size
            except OSError:
                continue
    return total


class MetricsCollector:
    """Recolecta métricas del sistema y de la API principal."""

    def __init__(
        self,
        metrics_db: MetricsDB,
        *,
        api_base_url: str,
        log_dir: Path,
        workspace_dir: Path,
        data_retention_days: int = 30,
        cleanup_every_cycles: int = 60,
    ):
        self.metrics_db = metrics_db
        self.api_base_url = api_base_url.rstrip("/")
        self.log_dir = log_dir
        self.workspace_dir = workspace_dir
        self.data_retention_days = data_retention_days
        self.cleanup_every_cycles = cleanup_every_cycles
        self._running = False
        self._cycle = 0
        self._thread: threading.Thread | None = None
        psutil.cpu_percent(interval=None)

    def check_llm_health(self, provider: str = "default") -> None:
        url = f"{self.api_base_url}/api/health"
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                latency_ms = (time.perf_counter() - start) * 1000
                llm_ok = False
                if response.status == 200:
                    data = json.loads(response.read().decode("utf-8"))
                    llm_ok = bool(data.get("llm_reachable", False))
                self.metrics_db.add_llm_health(provider=provider, is_reachable=llm_ok, latency_ms=latency_ms)
        except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError) as exc:
            self.metrics_db.add_llm_health(provider=provider, is_reachable=False, error=str(exc))

    def collect_system_snapshot(self) -> None:
        items: list[tuple[str, float, str]] = []

        cpu = psutil.cpu_percent(interval=None)
        items.append(("cpu_usage_percent", cpu, "%"))

        memory = psutil.virtual_memory()
        items.append(("memory_usage_percent", memory.percent, "%"))

        try:
            disk = psutil.disk_usage(str(self.workspace_dir))
            items.append(("system_disk_usage_percent", disk.percent, "%"))
        except OSError as exc:
            logger.debug("Disk usage skipped: %s", exc)

        pdfs_dir = self.workspace_dir / "pdfs"
        if pdfs_dir.is_dir():
            pdf_files = list(pdfs_dir.glob("*.pdf"))
            pdf_bytes = sum(f.stat().st_size for f in pdf_files)
            items.append(("pdf_count", float(len(pdf_files)), "files"))
            items.append(("pdf_total_size_mb", round(pdf_bytes / (1024 * 1024), 2), "MB"))

        if self.log_dir.is_dir():
            log_bytes = _files_size_bytes(self.log_dir, "*.log*")
            items.append(("logs_disk_usage_mb", round(log_bytes / (1024 * 1024), 2), "MB"))

        self._cycle += 1
        if self._cycle % 5 == 1:
            tracked = (self.workspace_dir / "pdfs", self.log_dir)
            workspace_bytes = sum(_tree_size_bytes(p) for p in tracked if p.exists())
            items.append(("workspace_disk_usage_mb", round(workspace_bytes / (1024 * 1024), 2), "MB"))

        self.metrics_db.add_system_metrics(items)

    def _maybe_cleanup(self) -> None:
        if self.cleanup_every_cycles <= 0 or self._cycle % self.cleanup_every_cycles != 0:
            return
        try:
            self.metrics_db.cleanup_old_data(days_to_keep=self.data_retention_days)
            logger.info("Auto-cleanup: datos > %s días eliminados", self.data_retention_days)
        except Exception as exc:
            logger.warning("Auto-cleanup failed: %s", exc)

    def run_once(self) -> None:
        self.check_llm_health()
        self.collect_system_snapshot()
        self._maybe_cleanup()

    def start_periodic_collection(self, interval_seconds: int) -> None:
        if self._running:
            return

        def collector_loop() -> None:
            while self._running:
                try:
                    self.run_once()
                except Exception as exc:
                    logger.error("Collector error: %s", exc)
                time.sleep(interval_seconds)

        self._running = True
        self._thread = threading.Thread(target=collector_loop, daemon=True, name="metrics-collector")
        self._thread.start()
        logger.info("Collector started (interval=%ss)", interval_seconds)

    def stop_periodic_collection(self) -> None:
        self._running = False
        logger.info("Collector stopped")

