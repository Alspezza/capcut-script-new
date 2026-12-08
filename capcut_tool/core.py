"""Анализ проекта и применение изменений."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import matching
from .project import DraftProject

DB_FLOOR = -60.0
DEFAULT_CLIP = {
    "scale": {"x": 1.0, "y": 1.0},
    "rotation": 0.0,
    "rotation3d": [],
    "transform": {"x": 0.0, "y": 0.0},
    "flip": {"vertical": False, "horizontal": False},
    "alpha": 1.0,
}


# --------------------------------------------------------------------- утилиты
def db_to_volume(db: float) -> float:
    """дБ -> линейный коэффициент громкости (как хранит CapCut)."""
    return float(10.0 ** (float(db) / 20.0))


def volume_to_db(volume: Optional[float]) -> Optional[float]:
    try:
        value = float(volume)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return 20.0 * math.log10(value)


def format_db(volume: Optional[float]) -> str:
    db = volume_to_db(volume)
    if db is None:
        return "−∞ дБ"
    return "%+.1f дБ" % db


def format_percent(scale: Optional[float]) -> str:
    try:
        return "%.1f%%" % (float(scale) * 100.0)
    except (TypeError, ValueError):
        return "—"


def format_timecode(us: int) -> str:
    total_ms = max(0, int(us)) // 1000
    ms = total_ms % 1000
    total_s = total_ms // 1000
    s = total_s % 60
    m = (total_s // 60) % 60
    h = total_s // 3600
    if h:
        return "%d:%02d:%02d.%03d" % (h, m, s, ms)
    return "%02d:%02d.%03d" % (m, s, ms)


# -------------------------------------------------------------------- структуры
@dataclass
class Change:
    category: str            # volume | delete | scale
    track_index: int
    track_label: str
    segment_id: str
    clip_name: str
    start_us: int
    old_value: Any
    new_value: Any
    rule_id: str
    rule_label: str

    @property
    def category_label(self) -> str:
        return {"volume": "Громкость", "delete": "Удаление", "scale": "Масштаб"}[self.category]

    def old_display(self) -> str:
        if self.category == "volume":
            return format_db(self.old_value)
        if self.category == "scale":
            return format_percent(self.old_value)
        return "—"

    def new_display(self) -> str:
        if self.category == "volume":
            return format_db(self.new_value)
        if self.category == "scale":
            return format_percent(self.new_value)
        return "удалить клип"


@dataclass
class Plan:
    project_path: str
    changes: List[Change] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    rule_matches: Dict[str, int] = field(default_factory=dict)
    audio_scanned: int = 0
    video_scanned: int = 0
    stale: bool = False

    def count(self, category: str) -> int:
        return sum(1 for c in self.changes if c.category == category)

    @property
    def total(self) -> int:
        return len(self.changes)

    def matches_for(self, rule_id: str) -> int:
        return int(self.rule_matches.get(rule_id, 0))

    def summary_text(self) -> str:
        if self.stale:
            return "Настройки изменились — нажмите «Анализировать»."
        if not self.changes:
            return "Изменений нет — всё уже соответствует правилам."
        return (
            "К изменению: %d  (громкость: %d, масштаб: %d, удаление: %d)"
            % (
                self.total,
                self.count("volume"),
                self.count("scale"),
                self.count("delete"),
            )
        )


@dataclass
class ApplyResult:
    backup: Optional[str]
    changes_applied: int
    clips_deleted: int
    skipped: int


# ---------------------------------------------------------------------- анализ
def _enabled(rules):
    return [r for r in rules if r.get("enabled", True)]


def find_audio_rule(name: str, rules) -> Optional[dict]:
    key = matching.normalize_sound(name)
    if not key:
        return None
    for rule in rules:
        rule_key = matching.normalize_sound(rule.get("sound", ""))
        if not rule_key:
            continue
        if key == rule_key or key.startswith(rule_key + "_"):
            return rule
    return None


def analyze(project: DraftProject, audio_rules, scale_rules) -> Plan:
    plan = Plan(project_path=str(project.path))
    audio_rules = _enabled(audio_rules)
    scale_rules = _enabled(scale_rules)

    # парные ключи правил (для предупреждения о дублях)
    seen_keys: Dict[str, str] = {}
    for rule in audio_rules:
        key = matching.normalize_sound(rule.get("sound", ""))
        if not key:
            continue
        if key in seen_keys:
            plan.warnings.append(
                "В правилах дважды указан звук «%s» — будет использовано первое правило."
                % rule.get("sound", "")
            )
        else:
            seen_keys[key] = str(rule.get("id"))

    audio_index = video_index = 0
    for track_index, track in enumerate(project.tracks):
        track_type = track.get("type")
        segments = track.get("segments")
        if not isinstance(segments, list):
            continue
        if track_type == "audio":
            audio_index += 1
            label = "Аудио %d" % audio_index
            for segment in segments:
                if not isinstance(segment, dict):
                    continue
                plan.audio_scanned += 1
                material_id = segment.get("material_id") or ""
                name = project.audio_name(material_id)
                if not name:
                    continue
                rule = find_audio_rule(name, audio_rules)
                if rule is None:
                    continue
                rule_id = str(rule.get("id"))
                plan.rule_matches[rule_id] = plan.rule_matches.get(rule_id, 0) + 1
                action = (rule.get("action") or "set").lower()
                start = int((segment.get("target_timerange") or {}).get("start") or 0)
                if action == "delete":
                    plan.changes.append(
                        Change(
                            category="delete",
                            track_index=track_index,
                            track_label=label,
                            segment_id=str(segment.get("id") or ""),
                            clip_name=name,
                            start_us=start,
                            old_value=segment.get("volume"),
                            new_value=None,
                            rule_id=rule_id,
                            rule_label=rule.get("sound", ""),
                        )
                    )
                    continue
                try:
                    target_db = float(rule.get("db"))
                except (TypeError, ValueError):
                    plan.warnings.append(
                        "Правило «%s»: не задана громкость в дБ — пропущено." % name
                    )
                    continue
                new_volume = db_to_volume(target_db)
                old_volume = segment.get("volume")
                try:
                    old_float = float(old_volume)
                except (TypeError, ValueError):
                    old_float = 1.0
                if abs(old_float - new_volume) <= 1e-5:
                    continue
                plan.changes.append(
                    Change(
                        category="volume",
                        track_index=track_index,
                        track_label=label,
                        segment_id=str(segment.get("id") or ""),
                        clip_name=name,
                        start_us=start,
                        old_value=old_volume,
                        new_value=new_volume,
                        rule_id=rule_id,
                        rule_label=rule.get("sound", ""),
                    )
                )
        elif track_type == "video":
            video_index += 1
            label = "Видео %d" % video_index
            for segment in segments:
                if not isinstance(segment, dict):
                    continue
                plan.video_scanned += 1
                material_id = segment.get("material_id") or ""
                name = project.video_name(material_id)
                if not name:
                    continue
                rule = None
                for candidate in scale_rules:
                    matcher = matching.make_scale_matcher(candidate)
                    if matcher(name):
                        rule = candidate
                        break
                if rule is None:
                    continue
                rule_id = str(rule.get("id"))
                plan.rule_matches[rule_id] = plan.rule_matches.get(rule_id, 0) + 1
                try:
                    percent = float(rule.get("percent", 125.0))
                except (TypeError, ValueError):
                    continue
                new_scale = percent / 100.0
                clip = segment.get("clip")
                old_scale = 1.0
                if isinstance(clip, dict):
                    scale = clip.get("scale")
                    if isinstance(scale, dict) and scale.get("x") is not None:
                        try:
                            old_scale = float(scale.get("x"))
                        except (TypeError, ValueError):
                            old_scale = 1.0
                if abs(old_scale - new_scale) <= 0.001:
                    continue
                start = int((segment.get("target_timerange") or {}).get("start") or 0)
                plan.changes.append(
                    Change(
                        category="scale",
                        track_index=track_index,
                        track_label=label,
                        segment_id=str(segment.get("id") or ""),
                        clip_name=name,
                        start_us=start,
                        old_value=old_scale,
                        new_value=new_scale,
                        rule_id=rule_id,
                        rule_label=rule.get("name") or rule.get("pattern", ""),
                    )
                )

    for rule in audio_rules:
        rid = str(rule.get("id"))
        if plan.matches_for(rid) == 0:
            plan.warnings.append("Звук не найден в проекте: %s" % rule.get("sound", ""))
    for rule in scale_rules:
        rid = str(rule.get("id"))
        if plan.matches_for(rid) == 0:
            plan.warnings.append(
                "Футаж не найден в проекте: %s" % (rule.get("name") or rule.get("pattern", ""))
            )

    plan.changes.sort(key=lambda c: (c.start_us, c.category))
    return plan


# -------------------------------------------------------------------- применение
def _set_scale(segment: dict, scale_value: float) -> None:
    clip = segment.get("clip")
    if not isinstance(clip, dict):
        clip = dict(DEFAULT_CLIP)
        segment["clip"] = clip
    scale = clip.get("scale")
    if not isinstance(scale, dict):
        scale = {"x": 1.0, "y": 1.0}
    scale["x"] = round(scale_value, 6)
    scale["y"] = round(scale_value, 6)
    clip["scale"] = scale


def apply_plan(project: DraftProject, plan: Plan, create_backup: bool = True) -> ApplyResult:
    if not plan.changes:
        return ApplyResult(backup=None, changes_applied=0, clips_deleted=0, skipped=0)

    delete_by_track: Dict[int, set] = defaultdict(set)
    for change in plan.changes:
        if change.category == "delete":
            delete_by_track[change.track_index].add(change.segment_id)

    deleted = 0
    for track_index, segment_ids in delete_by_track.items():
        track = project.tracks[track_index]
        segments = track.get("segments") or []
        kept = []
        for segment in segments:
            if isinstance(segment, dict) and str(segment.get("id")) in segment_ids:
                deleted += 1
                continue
            kept.append(segment)
        track["segments"] = kept

    # Индекс сегментов по (дорожка, id) для точечных правок.
    index: Dict[tuple, dict] = {}
    for track_index, track in enumerate(project.tracks):
        for segment in track.get("segments") or []:
            if isinstance(segment, dict):
                index[(track_index, str(segment.get("id")))] = segment

    applied = skipped = 0
    for change in plan.changes:
        if change.category == "delete":
            continue
        segment = index.get((change.track_index, change.segment_id))
        if segment is None:
            skipped += 1
            continue
        if change.category == "volume":
            new_volume = round(float(change.new_value), 6)
            segment["volume"] = new_volume
            if new_volume > 0:
                segment["last_nonzero_volume"] = new_volume
        elif change.category == "scale":
            _set_scale(segment, float(change.new_value))
        applied += 1

    backup_path = project.save(create_backup=create_backup)
    return ApplyResult(
        backup=str(backup_path) if backup_path else None,
        changes_applied=applied,
        clips_deleted=deleted,
        skipped=skipped,
    )
