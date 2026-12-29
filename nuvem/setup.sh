#!/bin/bash
# Puts CuraEngine 5.7.1 (same version as the PC) in /opt/cura. Linux x86-64, ~310 MB download. Idempotent.
set -euo pipefail
DIR="${CURA_DIR:-/opt/cura}"
[ -x "$DIR/squashfs-root/CuraEngine" ] && exit 0
mkdir -p "$DIR" && cd "$DIR"
curl -sSfL --retry 3 -o cura.AppImage \
  https://github.com/Ultimaker/Cura/releases/download/5.7.1/UltiMaker-Cura-5.7.1-linux-X64.AppImage
chmod +x cura.AppImage
./cura.AppImage --appimage-extract >/dev/null
rm cura.AppImage
