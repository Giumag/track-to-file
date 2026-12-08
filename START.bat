@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Spotify to MP3

REM Avvio rapido: dopo il primo setup entra subito nel bootstrap del venv.
if not "%~1"=="--repair" if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "bootstrap.py"
    exit /b %errorlevel%
)

set "PY_SPEC="
py -3.14 -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)" >nul 2>&1
if not errorlevel 1 set "PY_SPEC=-3.14"
if not defined PY_SPEC (
    py -3.13 -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_SPEC=-3.13"
)
if not defined PY_SPEC (
    py -3.12 -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_SPEC=-3.12"
)
if not defined PY_SPEC (
    py -3.11 -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_SPEC=-3.11"
)
if not defined PY_SPEC (
    py -3.10 -c "import sys; raise SystemExit(0 if sys.platform == 'win32' else 1)" >nul 2>&1
    if not errorlevel 1 set "PY_SPEC=-3.10"
)

if not defined PY_SPEC (
    echo.
    echo [ERRORE] Non trovo Python Windows 3.10, 3.11, 3.12, 3.13 o 3.14 tramite il launcher py.
    echo Esegui "py -0p" per vedere le installazioni disponibili.
    pause
    exit /b 1
)

py %PY_SPEC% "bootstrap.py" %*
exit /b %errorlevel%
