#!/usr/bin/env bash
# Builds dist/sik-radio-configurator_<version>_all.deb for Debian, Ubuntu and Raspberry Pi OS.
# The package holds the Python source; apt installs Python, Tk and pyserial with it.
# Usage: ./build_deb.sh [version]    (default: taken from the latest git tag)
set -euo pipefail
umask 022
cd "$(dirname "$0")"

PKG=sik-radio-configurator

# v1.2.0 -> 1.2.0, v1.2.0-rc1 -> 1.2.0~rc1 (sorts before 1.2.0),
# 5 commits after v1.1.0 -> 1.1.0+5.gabc1234 (sorts after 1.1.0)
version="${1:-}"
if [ -z "$version" ]; then
    sha="$(git rev-parse --short HEAD 2>/dev/null)" || {
        echo "Not a git checkout. Pass the version, e.g. ./build_deb.sh 1.2.0"
        exit 1
    }
    version="$(git describe --tags --match 'v[0-9]*' 2>/dev/null || echo "0-0-g$sha")"
fi
version="$(sed -E 's/^v//; s/-([0-9]+)-g([0-9a-f]+)$/+\1.g\2/; s/-/~/g' <<<"$version")"
dpkg --validate-version "$version"

root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"

install -Dm 644 -t "$root/usr/share/$PKG" sik_tool.py sik_core.py sik_help.py
install -Dm 644 LICENSE "$root/usr/share/doc/$PKG/copyright"
install -d "$root/usr/bin" "$root/usr/share/applications" "$root/DEBIAN"

cat > "$root/usr/bin/$PKG" <<EOF
#!/bin/sh
exec /usr/bin/python3 /usr/share/$PKG/sik_tool.py "\$@"
EOF
chmod 755 "$root/usr/bin/$PKG"

cat > "$root/usr/share/applications/$PKG.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SiK Radio Configurator
Comment=Set up and pair SiK telemetry radios
Exec=$PKG
Icon=network-wireless
Terminal=false
Categories=Utility;
EOF

cat > "$root/DEBIAN/control" <<EOF
Package: $PKG
Version: $version
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.8), python3-tk, python3-serial (>= 3.5)
Recommends: fonts-dejavu-core
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Maintainer: m-a-r-o <m-a-r-o@users.noreply.github.com>
Homepage: https://github.com/m-a-r-o/SiK-Radio-Configurator
Description: set up and pair SiK telemetry radios
 Reads, edits, pairs and checks SiK telemetry radios (3DR, RFD, HolyBro,
 HM-TRP and clones) over USB, or over the air through a linked radio.
 .
 Your user must be in the 'dialout' group to open the radios' serial ports.
EOF

mkdir -p dist
deb="dist/${PKG}_${version}_all.deb"
dpkg-deb --root-owner-group --build "$root" "$deb"
echo "Install it with: sudo apt install ./$deb"
