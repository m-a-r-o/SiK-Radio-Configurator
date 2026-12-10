@echo off
rem SiK Radio Tool launcher. Finds Python, installs pyserial on first run, then shows a menu.
setlocal
cd /d "%~dp0"
title SiK Radio Tool

rem ---- find Python 3 (py launcher first, then python on PATH) ----
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY (
    echo.
    echo  Python 3 is not installed.
    echo  Install it from https://www.python.org/downloads/  and tick "Add python.exe to PATH",
    echo  then run this file again. Or download SiK-Radio-Tool.exe from the GitHub Releases page,
    echo  which needs no Python.
    echo.
    start "" https://www.python.org/downloads/
    pause
    exit /b 1
)

rem ---- check Tkinter, install pyserial once ----
%PY% -c "import tkinter" >nul 2>&1 || (
    echo  This Python has no Tkinter. Reinstall Python from python.org with "tcl/tk" ticked.
    pause
    exit /b 1
)
%PY% -c "import serial" >nul 2>&1 || (
    echo  First run: installing pyserial ...
    %PY% -m pip install --user --disable-pip-version-check -r requirements.txt || (
        echo  Could not install pyserial. Check your internet connection and try again.
        pause
        exit /b 1
    )
)

rem ---- menu ----
echo.
echo  SiK Radio Tool
echo  --------------
echo   1. Open GUI (real radios)
echo   2. Open GUI (simulated radios, safe to play with)
echo   3. Run self-test (simulated radios, about 2 min)
echo   4. List COM ports
echo.
set "choice=1"
set /p choice="Choose 1-4 [Enter = 1]: "

if "%choice%"=="1" start "SiK Radio Tool" /min %PY% sik_tool.py & goto :eof
if "%choice%"=="2" start "SiK Radio Tool (sim)" /min %PY% sik_tool.py --sim & goto :eof
if "%choice%"=="3" %PY% selftest_sim.py & pause & goto :eof
if "%choice%"=="4" %PY% sik_tool.py list & pause & goto :eof
echo  Invalid choice "%choice%".
pause
