"""Хранение настроек и пресетов между запусками."""

from __future__ import annotations

import copy
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

from . import APP_ID
from .preset import APP_VERSION, default_config

CONFIG_FILENAME = "config.json"


def config_dir() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_ID
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData/Roaming")) / APP_ID
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / APP_ID
    return base


def config_path() -> Path:
    return config_dir() / CONFIG_FILENAME


def _ensure_ids(rules: List[dict]) -> List[dict]:
    result = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        rule = dict(rule)
        if not rule.get("id"):
            rule["id"] = uuid.uuid4().hex
        result.append(rule)
    return result


def _normalize_config(raw: Any) -> Dict[str, Any]:
    base = default_config()
    if not isinstance(raw, dict):
        return base
    out = copy.deepcopy(base)
    if isinstance(raw.get("audio_rules"), list):
        out["audio_rules"] = _ensure_ids(raw["audio_rules"])
    if isinstance(raw.get("scale_rules"), list):
        out["scale_rules"] = _ensure_ids(raw["scale_rules"])
    if isinstance(raw.get("options"), dict):
        out["options"].update(
            {k: v for k, v in raw["options"].items() if k in out["options"]}
        )
    if isinstance(raw.get("last_project"), str):
        out["last_project"] = raw["last_project"]
    return out


def load_config() -> Dict[str, Any]:
    path = config_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_config()
    return _normalize_config(raw)


def save_config(config: Dict[str, Any]) -> None:
    path = config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, path)
    except OSError:
        # Настройки не критичны — молча продолжаем.
        pass


def export_preset(path, config: Dict[str, Any]) -> None:
    data = {
        "version": APP_VERSION,
        "audio_rules": config.get("audio_rules", []),
        "scale_rules": config.get("scale_rules", []),
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def import_preset(path) -> Dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Файл пресета имеет неверный формат.")
    if not isinstance(raw.get("audio_rules"), list) and not isinstance(
        raw.get("scale_rules"), list
    ):
        raise ValueError("В файле пресета нет правил (audio_rules / scale_rules).")
    base = default_config()
    if isinstance(raw.get("audio_rules"), list):
        base["audio_rules"] = _ensure_ids(raw["audio_rules"])
    if isinstance(raw.get("scale_rules"), list):
        base["scale_rules"] = _ensure_ids(raw["scale_rules"])
    return base
