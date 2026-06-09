@echo off
cd /d "%~dp0src\backend"

call .venv\Scripts\activate.bat 2>nul
if errorlevel 1 (
    if not exist ".venv\Scripts\activate.bat" (
        echo Creando entorno virtual...
        python -m venv .venv
    )
    call .venv\Scripts\activate.bat
)

if not exist ".env" (
    copy .env.example .env >nul
    echo Archivo .env creado. Editalo si necesitas cambiar el modelo.
)

pip install -r requirements.txt -q 2>nul
pip install -r ..\metrics\requirements.txt -q 2>nul

echo Generando frontend index.html...
python ..\frontend\build_index.py

echo.
echo ========================================
echo   LLM Agent
echo   API:     http://localhost:8000
echo   Logs:    http://localhost:8001
echo   Metrics: http://localhost:8002
echo ========================================
echo.

python scripts\run_dev.py
exit /b %ERRORLEVEL%
