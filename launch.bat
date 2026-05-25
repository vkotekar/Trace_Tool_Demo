@echo off
cd /d "%~dp0"
title Badger Traceability Tool
echo Starting Badger Traceability Tool...
echo.

set PYTHON=%APPDATA%\uv\python\cpython-3.13-windows-x86_64-none\python.exe
if exist "%PYTHON%" (
    "%PYTHON%" server.py
    goto :end
)

:: Fallback: try system python
python server.py 2>nul
if errorlevel 1 (
    python3 server.py 2>nul
)

:end
pause
