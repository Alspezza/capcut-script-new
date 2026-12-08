#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 app.py
else
  echo "Python 3 не найден. Установите его с https://python.org"
  read -r -p "Нажмите Enter, чтобы закрыть..."
fi
