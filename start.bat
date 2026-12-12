@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"

set "install_deps="
if exist ".venv\Scripts\python.exe" if exist ".venv\Scripts\pythonw.exe" goto check

:setup
echo [1/2] Creating virtual environment (.venv) ...
python -m venv .venv
if errorlevel 1 goto fail
set "install_deps=1"

:check
set "console_python=%~dp0.venv\Scripts\python.exe"
set "window_python=%~dp0.venv\Scripts\pythonw.exe"
set "base_python="
rem Use the venv's configured Python directly while keeping venv packages.
rem This also avoids DLL and integrity problems with copied venv redirectors.
for /f "delims=" %%I in ('.venv\Scripts\python.exe -c "import sys; print(sys._base_executable)"') do set "base_python=%%I"
if not defined base_python goto check_imports
if /i "%base_python%"=="%console_python%" goto check_imports
for %%I in ("%base_python%") do set "base_pythonw=%%~dpIpythonw.exe"
if not exist "%base_pythonw%" goto check_imports
set "__PYVENV_LAUNCHER__=%console_python%"
"%base_python%" -c "import ctypes, ssl, sys; assert sys.prefix != sys.base_prefix" >nul 2>&1
if errorlevel 1 goto check_imports
set "console_python=%base_python%"
set "window_python=%base_pythonw%"
goto run

:check_imports
set "__PYVENV_LAUNCHER__="
"%console_python%" -c "import ctypes, ssl"
if errorlevel 1 goto fail

:run
if defined install_deps (
    echo [2/2] Installing dependencies ...
    "%console_python%" -m pip install -r requirements.txt
    if errorlevel 1 goto fail
)
if /i "%~1"=="--selftest" goto selftest
if defined __PYVENV_LAUNCHER__ set "__PYVENV_LAUNCHER__=%~dp0.venv\Scripts\pythonw.exe"
start "" "%window_python%" "%~dp0main.py" --upgrade-running %*
if errorlevel 1 goto fail
exit /b 0

:selftest
"%console_python%" "%~dp0main.py" %*
exit /b %errorlevel%

:fail
echo.
echo Could not start GameTranslator. Check the error above or logs\translator.log.
echo To recreate the virtual environment with Python 3.10+:
echo   python -m venv .venv
echo   .venv\Scripts\python -m pip install -r requirements.txt
pause
exit /b 1
