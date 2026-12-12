@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title HanFont Studio - Local Web Server

set "PY_CMD="
for %%P in ("py -3" "python" "python3") do (
    if not defined PY_CMD (
        %%~P -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>&1
        if !errorlevel! equ 0 set "PY_CMD=%%~P"
    )
)

if not defined PY_CMD (
    echo [ERROR] Python 3.9+ not found. Please install Python 3.11 and check "Add to PATH".
    pause
    exit /b 1
)

echo Starting HanFont Studio Web UI at http://127.0.0.1:8765/ ...
%PY_CMD% hanfont_entry.py
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to start. Run build_exe.bat or: %PY_CMD% -m pip install -e .
    pause
    exit /b 1
)
pause
endlocal
