@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" goto setup
goto deps

:setup
echo [1/4] Creating virtual environment (.venv) ...
python -m venv .venv
if errorlevel 1 goto fail

:deps
echo [2/4] Installing dependencies + PyInstaller ...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller pillow
if errorlevel 1 goto fail

echo [3/4] Generating icon ...
".venv\Scripts\python.exe" tools\make_icon.py

echo [4/4] Building dist\GameTranslator\ (folder edition, no self-extraction) ...
rem tools\pyi_bootstrap\sitecustomize.py lets PyInstaller's isolated child import PySide6
rem (works around the conda ICU conflict on Windows).
set "PYTHONPATH=%~dp0tools\pyi_bootstrap;%PYTHONPATH%"
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --log-level WARN GameTranslator.spec
if errorlevel 1 goto fail
if exist "dist\GameTranslator\logs" rmdir /s /q "dist\GameTranslator\logs"
if exist "dist\GameTranslator\config.json" del /q "dist\GameTranslator\config.json"
rem Ensure built binaries do not inherit Low Mandatory Level from a sandboxed folder.
icacls "dist\GameTranslator" /setintegritylevel (OI)(CI)Medium >nul 2>&1

echo.
echo Done. Run: dist\GameTranslator\GameTranslator.exe
echo (Keep the whole GameTranslator folder together.)
exit /b 0

:fail
echo.
echo Build failed. See the messages above.
pause
exit /b 1
