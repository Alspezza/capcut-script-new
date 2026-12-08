"""Сопоставление имён файлов с правилами.

CapCut хранит у каждого клипа имя исходного файла. Один и тот же звук может
встречаться в проекте десятки раз, причём имя может отличаться «хвостом»
(например ``..._0_60.wav`` и ``..._0_87.wav`` — это один и тот же звук,
обрезанный по-разному). Поэтому имя нормализуется:

    "lib_type_px_oldfashioned-typewriter-20367_0_87.wav"
        -> "lib_type_px_oldfashioned_typewriter_20367"

Правило хранит «человеческое» имя файла из PDF, а сравнение идёт по
нормализованному ключу: точное совпадение либо ключ + "_" в начале
(на случай дополнительных суффиксов).
"""

from __future__ import annotations

import os
import re

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_TRAILING_TRIM_SUFFIX = re.compile(r"_(?:0|1|2)_\d+$")


def file_stem(name: str) -> str:
    """Возвращает имя файла без каталога и расширения (как есть)."""
    text = str(name or "").replace("\\", "/")
    base = os.path.basename(text)
    stem, _ext = os.path.splitext(base)
    return stem.strip()


def normalize_sound(name: str) -> str:
    """Нормализует имя звука для сравнения с правилом."""
    stem = file_stem(name).lower()
    # Убираем хвост вида _0_60 / _1_45 / _2_13 (варианты обрезки одного звука).
    stem = _TRAILING_TRIM_SUFFIX.sub("", stem)
    stem = _NON_ALNUM.sub("_", stem).strip("_")
    return stem


def sound_matches(file_name: str, rule_key: str) -> bool:
    """Проверяет, относится ли файл к правилу ``rule_key``.

    ``rule_key`` должен быть уже нормализован (см. normalize_sound).
    """
    if not rule_key:
        return False
    current = normalize_sound(file_name)
    if not current:
        return False
    return current == rule_key or current.startswith(rule_key + "_")


def make_scale_matcher(rule: dict):
    """Возвращает функцию (basename -> bool) для правила масштаба."""
    mode = (rule.get("type") or "regex").lower()
    pattern = str(rule.get("pattern") or "").strip()

    if mode == "all" or not pattern:
        return lambda _name: True

    if mode == "contains":
        needle = pattern.lower()
        return lambda name: needle in str(name or "").lower()

    if mode == "glob":
        import fnmatch

        pat = pattern.lower()
        return lambda name: fnmatch.fnmatch(str(name or "").lower(), pat)

    # regex (по умолчанию); если регулярка битая — работаем как с подстрокой.
    try:
        rx = re.compile(pattern, re.IGNORECASE)
    except re.error:
        needle = pattern.lower()
        return lambda name: needle in str(name or "").lower()
    return lambda name: bool(rx.search(str(name or "")))


def is_valid_regex(pattern: str) -> bool:
    try:
        re.compile(pattern)
        return True
    except re.error:
        return False
