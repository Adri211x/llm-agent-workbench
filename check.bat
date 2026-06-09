@echo off
cd /d "%~dp0src\backend"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] No existe el entorno virtual. Ejecuta start.bat primero.
    pause >nul
    exit 1
)

".venv\Scripts\python.exe" -c "import sys; print(sys.executable)" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] El entorno virtual existe, pero su Python no arranca.
    echo.
    echo Causa habitual: .venv fue creado con el alias de Microsoft Store/WindowsApps
    echo y ahora apunta a un ejecutable inaccesible.
    echo.
    echo Solucion:
    echo   1. Borra la carpeta src\backend\.venv
    echo   2. Ejecuta start.bat para recrearla e instalar dependencias
    echo   3. Vuelve a ejecutar check.bat
    echo.
    echo Detalle tecnico:
    ".venv\Scripts\python.exe" -c "import sys; print(sys.executable)"
    pause >nul
    exit 1
)

".venv\Scripts\python.exe" scripts\verify.py %*
set ERR=%ERRORLEVEL%

echo.
echo Pulsa cualquier tecla para cerrar...
pause >nul
exit %ERR%
