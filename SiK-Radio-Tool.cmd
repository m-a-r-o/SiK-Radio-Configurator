@echo off
rem Opens the SiK Radio Configurator. Installs pyserial on first run.
setlocal
cd /d "%~dp0"

set "PY="
py -3 -c "import tkinter" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import tkinter" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3 is not installed. Get it from https://www.python.org/downloads/
    echo ^(tick "Add python.exe to PATH"^), or use SiK-Radio-Tool.exe from the GitHub Releases page.
    start "" https://www.python.org/downloads/
    pause
    exit /b 1
)

%PY% -c "import serial" >nul 2>&1 || (
    echo Installing pyserial, one time only ...
    %PY% -m pip install --user --disable-pip-version-check -q -r requirements.txt || (
        echo Could not install pyserial. Check your internet connection.
        pause
        exit /b 1
    )
)

start "" /min %PY% sik_tool.py
