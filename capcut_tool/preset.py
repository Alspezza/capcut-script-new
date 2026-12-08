"""Пресеты по умолчанию.

Данные взяты из PDF «Document 2.pdf» (13 пунктов) и скриншотов HUD-футажа.

Важно: в PDF два звука указаны дважды с разной громкостью:
  * px_descent-whoosh-long-cinematic-sound-effect-405921.wav — -20 дБ (стр. 1) и -17.5 дБ (стр. 3)
  * px_whoosh-bright-panning-6-620360.wav                  — -22 дБ (стр. 2) и -23 дБ (стр. 3)
В пресете используются значения со стр. 1–2 (-20 и -22).
Их можно поменять в приложении на вкладке «Звуки».
"""

from __future__ import annotations

import copy
import uuid

APP_VERSION = 1

# Уровни громкости из PDF.
DEFAULT_AUDIO_RULES = [
    {
        "sound": "px_descent-whoosh-long-cinematic-sound-effect-405921.wav",
        "action": "set",
        "db": -20.0,
        "enabled": True,
        "note": "PDF стр. 1: -20 дБ, стр. 3: -17.5 дБ. Выбран вариант -20 дБ.",
    },
    {
        "sound": "px_whoosh-deep-short-513923.wav",
        "action": "set",
        "db": -13.0,
        "enabled": True,
        "note": "PDF стр. 1.",
    },
    {
        "sound": "px_deep-swoosh-383771.wav",
        "action": "set",
        "db": -15.0,
        "enabled": True,
        "note": "PDF стр. 1.",
    },
    {
        "sound": "px_whoosh-short-realistic-379079.wav",
        "action": "set",
        "db": -17.0,
        "enabled": True,
        "note": "PDF стр. 1.",
    },
    {
        "sound": "lib_snapshot_px_camera-flash-2-494028_1_45.wav",
        "action": "set",
        "db": -10.0,
        "enabled": True,
        "note": "PDF стр. 1 (пятый пункт, картинка перешла на стр. 2).",
    },
    {
        "sound": "lib_type_px_oldfashioned-typewriter-20367_0_60.wav",
        "action": "set",
        "db": -1.0,
        "enabled": True,
        "note": "PDF стр. 2. Применяется и к вариантам _0_87 и т.п.",
    },
    {
        "sound": "lib_type_px_keyboard-typing-sound-effect-335503_0_60.wav",
        "action": "set",
        "db": -4.0,
        "enabled": True,
        "note": "PDF стр. 2. Применяется и к вариантам _0_114, _0_133 и т.п.",
    },
    {
        "sound": "px_whoosh-bright-panning-6-620360.wav",
        "action": "set",
        "db": -22.0,
        "enabled": True,
        "note": "PDF стр. 2: -22 дБ, стр. 3: -23 дБ. Выбран вариант -22 дБ.",
    },
    {
        "sound": "px_simple-whoosh-03-433005.wav",
        "action": "set",
        "db": -18.5,
        "enabled": True,
        "note": "PDF стр. 2.",
    },
    {
        "sound": "px_cinematic-bass-boom-free-370400.wav",
        "action": "set",
        "db": -10.0,
        "enabled": True,
        "note": "PDF стр. 3.",
    },
    {
        "sound": "px_ui-click-43196.wav",
        "action": "delete",
        "db": None,
        "enabled": True,
        "note": "PDF стр. 3: «Такие удалять» — клипы будут удалены из таймлайна.",
    },
]

# Масштаб HUD-футажа. Имена: hud_3_0, hub_14_0, hud_36_0 и т.п.
DEFAULT_SCALE_RULES = [
    {
        "name": "HUD-футаж (hud_/hub_)",
        "type": "regex",
        "pattern": r"(?:^|[^a-z0-9])(?:hud|hub)[ _\-]?\d+",
        "percent": 125.0,
        "enabled": True,
    }
]

DEFAULT_OPTIONS = {
    "create_backup": True,
    "warn_if_locked": True,
}


def _with_ids(rules):
    result = []
    for rule in copy.deepcopy(rules):
        rule.setdefault("id", uuid.uuid4().hex)
        result.append(rule)
    return result


def default_config() -> dict:
    return {
        "version": APP_VERSION,
        "audio_rules": _with_ids(DEFAULT_AUDIO_RULES),
        "scale_rules": _with_ids(DEFAULT_SCALE_RULES),
        "options": copy.deepcopy(DEFAULT_OPTIONS),
        "last_project": "",
    }


def default_preset() -> dict:
    """Пресет для экспорта/импорта (без последних путей и опций)."""
    return {
        "version": APP_VERSION,
        "audio_rules": _with_ids(DEFAULT_AUDIO_RULES),
        "scale_rules": _with_ids(DEFAULT_SCALE_RULES),
    }
