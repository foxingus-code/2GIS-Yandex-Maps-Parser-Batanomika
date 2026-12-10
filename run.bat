@echo off
cd /d "%~dp0"
set "PY=%~dp0..\parser-2gis-1.2.1\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Python environment not found.
  pause
  exit /b 1
)
"%PY%" app.py
if errorlevel 1 pause
