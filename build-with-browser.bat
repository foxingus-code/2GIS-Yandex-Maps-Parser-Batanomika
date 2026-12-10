@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0..\parser-2gis-1.2.1\.venv\Scripts\python.exe"
if not exist "%PY%" (
 echo Existing Python environment not found.
 pause
 exit /b 1
)
set PLAYWRIGHT_BROWSERS_PATH=0
"%PY%" -m playwright install chromium
if errorlevel 1 goto failed
set "BROWSERS=%~dp0..\parser-2gis-1.2.1\.venv\Lib\site-packages\playwright\driver\package\.local-browsers"
if not exist "%BROWSERS%" goto failed
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name Batanomika-Leads-AI --icon assets\icon.ico --add-data "assets;assets" --add-data "LICENSE-Parser2GIS.txt;." --collect-all customtkinter --collect-all playwright --add-data "%BROWSERS%;playwright/driver/package/.local-browsers" app.py
if errorlevel 1 goto failed
echo Build complete: dist\Batanomika-Leads-AI.exe
start "" "%~dp0dist"
pause
exit /b 0
:failed
echo Build failed. See the messages above.
pause
exit /b 1
