@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\parser-2gis-1.2.1\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Existing Python environment not found.
  pause
  exit /b 1
)
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name Batanomika-Leads-AI --icon assets\icon.ico --add-data "assets;assets" --add-data "LICENSE-Parser2GIS.txt;." --collect-all customtkinter --collect-all playwright app.py
if errorlevel 1 (
 pause
 exit /b 1
)
echo Build complete: dist\Batanomika-Leads-AI.exe
start "" "%~dp0dist"
pause
