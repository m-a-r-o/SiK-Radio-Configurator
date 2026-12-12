#!/usr/bin/env bash
# Builds dist/SiK-Radio-Tool: one standalone Linux executable, no Python needed to run it.
# Needs Python 3 with tkinter and venv to build (Debian/Ubuntu: sudo apt install python3-tk python3-venv).
# Pass --install to also add it to your applications menu (~/.local).
set -euo pipefail
cd "$(dirname "$0")"

python3 -c "import tkinter, venv" 2>/dev/null || {
    echo "Python 3 with tkinter and venv is required to build."
    echo "Debian/Ubuntu: sudo apt install python3-tk python3-venv"
    exit 1
}

[ -x .venv-build/bin/python ] || python3 -m venv .venv-build
.venv-build/bin/python -m pip install --disable-pip-version-check -q pyinstaller -r requirements.txt
.venv-build/bin/python -m PyInstaller --noconfirm --clean --onefile --windowed \
    --name SiK-Radio-Tool sik_tool.py

echo
echo "Built dist/SiK-Radio-Tool"

if [ "${1:-}" = "--install" ]; then
    bin="$HOME/.local/bin"
    apps="$HOME/.local/share/applications"
    mkdir -p "$bin" "$apps"
    install -m 755 dist/SiK-Radio-Tool "$bin/SiK-Radio-Tool"
    cat > "$apps/sik-radio-tool.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SiK Radio Configurator
Comment=Set up and pair SiK telemetry radios
Exec=$bin/SiK-Radio-Tool
Icon=network-wireless
Terminal=false
Categories=Utility;
EOF
    echo "Installed to $bin/SiK-Radio-Tool and added to the applications menu."
fi

if ! id -nG | grep -qw dialout; then
    echo
    echo "Note: you are not in the 'dialout' group, so the radios' serial ports may be refused."
    echo "Fix: sudo usermod -aG dialout \"$USER\"   then log out and back in."
fi
