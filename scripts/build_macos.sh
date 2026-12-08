#!/usr/bin/env bash
# Сборка .app для macOS.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "============================================"
echo " CapCut Sound & HUD Tool — сборка для macOS"
echo "============================================"

PYTHON="${PYTHON:-python3}"

"$PYTHON" -m pip install --upgrade pip pyinstaller
"$PYTHON" -m unittest discover -s tests

"$PYTHON" -m PyInstaller --noconfirm --clean --windowed \
  --name "CapCutSoundHudTool" \
  --icon "assets/icon.icns" \
  --osx-bundle-identifier "com.alspezza.capcutsoundhud" \
  app.py

ditto -c -k --sequesterRsrc --keepParent \
  "dist/CapCutSoundHudTool.app" \
  "dist/CapCutSoundHudTool-macOS.zip"

echo
echo "Готово:"
echo "  dist/CapCutSoundHudTool.app"
echo "  dist/CapCutSoundHudTool-macOS.zip"
echo
echo "Если macOS ругается на «неизвестного разработчика»:"
echo "  правый клик по .app -> Открыть, либо:"
echo "  xattr -dr com.apple.quarantine dist/CapCutSoundHudTool.app"
