@echo off
rem Builds dist\SiK-Radio-Tool.exe (standalone, no Python needed to run it).
setlocal
cd /d "%~dp0"
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY ( echo Python 3 is required to build. & pause & exit /b 1 )

if not exist .venv-build\Scripts\python.exe %PY% -m venv .venv-build || ( pause & exit /b 1 )
.venv-build\Scripts\python.exe -m pip install --disable-pip-version-check -q pyinstaller -r requirements.txt || ( pause & exit /b 1 )
.venv-build\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name SiK-Radio-Tool --hidden-import sik_sim sik_tool.py || ( pause & exit /b 1 )
echo.
echo Built dist\SiK-Radio-Tool.exe
if "%~1"=="" pause
