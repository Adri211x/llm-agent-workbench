#!/usr/bin/env python3
"""
Verificación completa del proyecto LLM Agent.

Ejecuta:
  1. Comprobación de estructura del proyecto
  2. Comprobación de imports del backend
  3. Suite de tests (pytest)
  4. Smoke test de la API (sin LLM externo)

Uso:
  python scripts/verify.py
  python scripts/verify.py --with-coverage
"""

from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BACKEND_DIR.parent
PROJECT_DIR = SRC_DIR.parent


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class VerifyReport:
    results: list[CheckResult] = field(default_factory=list)

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.results.append(CheckResult(name=name, ok=ok, detail=detail))

    @property
    def passed(self) -> bool:
        return all(r.ok for r in self.results)


def check_project_structure(report: VerifyReport) -> None:
    required = [
        SRC_DIR / "backend" / "app" / "main.py",
        SRC_DIR / "log_ui" / "backend" / "log_viewer.py",
        SRC_DIR / "log_ui" / "backend" / "logging_hub.py",
        SRC_DIR / "log_ui" / "backend" / "log_files.py",
        SRC_DIR / "log_ui" / "frontend" / "index.html",
        SRC_DIR / "backend" / "app" / "agent" / "loop.py",
        SRC_DIR / "backend" / "app" / "llm" / "client.py",
        SRC_DIR / "backend" / "app" / "services" / "documents.py",
        SRC_DIR / "frontend" / "index.html",
        SRC_DIR / "frontend" / "app.js",
        SRC_DIR / "frontend" / "style.css",
        SRC_DIR / "frontend" / "build_index.py",
        PROJECT_DIR / "start.bat",
        PROJECT_DIR / "README.md",
    ]
    missing = [str(path.relative_to(PROJECT_DIR)) for path in required if not path.exists()]
    report.add(
        "Estructura del proyecto",
        not missing,
        "Faltan: " + ", ".join(missing) if missing else "OK",
    )


def check_backend_imports(report: VerifyReport) -> None:
    sys.path.insert(0, str(BACKEND_DIR))
    sys.path.insert(0, str(SRC_DIR))
    modules = [
        "app.main",
        "app.config",
        "app.agent.loop",
        "app.agent.tools.registry",
        "app.llm.client",
        "app.services.documents",
        "log_ui.backend.logging_hub",
        "log_ui.backend.log_viewer",
        "app.models.schemas",
    ]
    errors: list[str] = []
    for module in modules:
        try:
            importlib.import_module(module)
        except Exception as exc:
            errors.append(f"{module}: {exc}")

    report.add(
        "Imports del backend",
        not errors,
        "; ".join(errors) if errors else f"{len(modules)} módulos OK",
    )


def sync_frontend_index(report: VerifyReport) -> None:
    script = SRC_DIR / "frontend" / "build_index.py"
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=SRC_DIR / "frontend",
        capture_output=True,
        text=True,
    )
    output = (result.stdout + "\n" + result.stderr).strip()
    tail = output.splitlines()[-1] if output else f"exit code {result.returncode}"
    report.add("Frontend index.html", result.returncode == 0, tail)


def run_pytest(report: VerifyReport, with_coverage: bool) -> None:
    tmp_dir = BACKEND_DIR / ".pytest_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "TMP": str(tmp_dir),
        "TEMP": str(tmp_dir),
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }

    cmd = [sys.executable, "-m", "pytest", "tests", "-q", "--tb=short", "-p", "no:cacheprovider"]
    if with_coverage:
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--cov=app",
            "--cov-report=term-missing",
            "--cov-fail-under=75",
        ]

    result = subprocess.run(
        cmd,
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )
    output = (result.stdout + "\n" + result.stderr).strip()
    tail = "\n".join(output.splitlines()[-8:])
    report.add(
        "Tests pytest",
        result.returncode == 0,
        tail or f"exit code {result.returncode}",
    )


def run_api_smoke(report: VerifyReport) -> None:
    sys.path.insert(0, str(BACKEND_DIR))
    try:
        from unittest.mock import AsyncMock, patch

        from fastapi.testclient import TestClient
        from app.main import app

        with patch("app.main.llm_client.is_reachable", new=AsyncMock(return_value=True)):
            client = TestClient(app)
            checks = [
                ("GET /api/health", lambda: client.get("/api/health").status_code == 200),
                ("GET /api/tools", lambda: client.get("/api/tools").status_code == 200),
                ("GET /", lambda: client.get("/").status_code == 200),
                ("GET /static/app.js", lambda: client.get("/static/app.js").status_code == 200),
            ]
            failed = [name for name, fn in checks if not fn()]
        report.add(
            "Smoke test API",
            not failed,
            "Falló: " + ", ".join(failed) if failed else f"{len(checks)} endpoints OK",
        )
    except Exception as exc:
        report.add("Smoke test API", False, str(exc))


def print_report(report: VerifyReport) -> None:
    print("\n=== Verificación LLM Agent ===\n")
    for item in report.results:
        icon = "OK" if item.ok else "FAIL"
        print(f"[{icon}] {item.name}")
        if item.detail:
            for line in item.detail.splitlines():
                print(f"      {line}")
    print()
    if report.passed:
        print("Resultado: TODO CORRECTO")
    else:
        print("Resultado: HAY ERRORES")
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verificación completa del proyecto")
    parser.add_argument(
        "--with-coverage",
        action="store_true",
        help="Ejecuta pytest con cobertura mínima del 75%%",
    )
    args = parser.parse_args()

    report = VerifyReport()
    check_project_structure(report)
    check_backend_imports(report)
    sync_frontend_index(report)
    run_pytest(report, with_coverage=args.with_coverage)
    run_api_smoke(report)
    print_report(report)
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
