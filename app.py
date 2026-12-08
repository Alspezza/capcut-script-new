#!/usr/bin/env python3
"""Точка входа приложения CapCut Sound & HUD Tool."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    try:
        from capcut_tool.ui import main
    except ImportError as exc:
        sys.stderr.write(
            "Не удалось загрузить графический интерфейс (%s).\n"
            "Проверьте, что Python установлен с поддержкой Tkinter.\n"
            "Можно использовать командную строку: python -m capcut_tool.cli --help\n" % exc
        )
        raise SystemExit(1)
    main()
