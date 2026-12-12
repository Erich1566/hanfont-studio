@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ========================================================
echo   HanFont Studio v1.0.0 - Windows Single EXE Builder
echo   Workdir: %cd%
echo ========================================================
echo.

set "PYCMD="
for %%V in (3.12 3.11 3.13 3.10) do (
    if not defined PYCMD (
        py -%%V --version >nul 2>&1
        if !errorlevel! == 0 set "PYCMD=py -%%V"
    )
)
if not defined PYCMD (
    py -3 --version >nul 2>&1
    if !errorlevel! == 0 set "PYCMD=py -3"
)
if not defined PYCMD (
    python --version >nul 2>&1
    if !errorlevel! == 0 set "PYCMD=python"
)
if not defined PYCMD (
    echo [ERROR] Python 3.10-3.13 not found. Please install Python 3.12 from python.org.
    pause
    exit /b 1
)

echo [1/4] Using Python: %PYCMD%
%PYCMD% --version

echo.
echo [2/4] Installing dependencies (fonttools, brotli, Pillow, numpy, opencv, shapely, pyinstaller)...
%PYCMD% -m pip install --upgrade pip >nul 2>&1
%PYCMD% -m pip install fonttools brotli Pillow numpy opencv-python-headless shapely pyinstaller > build_pip.log 2>&1
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies. See build_pip.log.
    pause
    exit /b 1
)
echo Dependencies ready.

echo.
echo [3/4] Running PyInstaller (this may take 1-3 minutes)...
%PYCMD% -m PyInstaller --noconfirm --clean hanfont.spec > build_exe.log 2>&1
if errorlevel 1 (
    echo [ERROR] PyInstaller failed. Last 25 lines of build_exe.log:
    powershell -NoProfile -Command "Get-Content build_exe.log -Tail 25"
    pause
    exit /b 1
)

echo.
echo [4/4] Done! Output: dist\hanfont.exe
echo Double-click dist\hanfont.exe to launch HanFont Studio v1.0.0.
pause
