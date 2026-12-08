"""Работа с файлами проекта CapCut: поиск, чтение, запись, бэкапы."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DRAFT_INFO_NAME = "draft_info.json"
DRAFT_CONTENT_NAME = "draft_content.json"
DRAFT_FILE_NAMES = (DRAFT_INFO_NAME, DRAFT_CONTENT_NAME)


class DraftError(Exception):
    """Базовая ошибка работы с драфтом."""


class DraftChangedError(DraftError):
    """Файл изменился на диске после загрузки."""


@dataclass
class DraftFileInfo:
    path: Path
    mtime: float
    size: int
    has_tracks: bool = False
    video_segments: int = 0
    audio_segments: int = 0
    read_error: str = ""

    @property
    def kind(self) -> str:
        return "info" if self.path.name == DRAFT_INFO_NAME else "content"

    @property
    def label(self) -> str:
        return "draft_info.json (CapCut 5+/6+)" if self.kind == "info" else "draft_content.json"


def _decode(raw: bytes) -> str:
    for enc in ("utf-8", "utf-8-sig", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def read_json(path: Path):
    raw = Path(path).read_bytes()
    text = _decode(raw)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise DraftError(
            "Не удалось прочитать JSON (%s). Файл повреждён или это не проект CapCut." % exc
        )


def count_segments(data) -> Tuple[int, int, bool]:
    video = audio = 0
    tracks = data.get("tracks") if isinstance(data, dict) else None
    if not isinstance(tracks, list):
        return 0, 0, False
    for track in tracks:
        if not isinstance(track, dict):
            continue
        segs = track.get("segments")
        if not isinstance(segs, list):
            continue
        if track.get("type") == "video":
            video += len(segs)
        elif track.get("type") == "audio":
            audio += len(segs)
    return video, audio, bool(tracks)


def inspect_draft_file(path: Path) -> Optional[DraftFileInfo]:
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return None
    info = DraftFileInfo(path=path, mtime=stat.st_mtime, size=stat.st_size)
    try:
        data = read_json(path)
    except DraftError as exc:
        info.read_error = str(exc)
        return info
    video, audio, has_tracks = count_segments(data)
    info.video_segments = video
    info.audio_segments = audio
    info.has_tracks = has_tracks
    return info


def scan_project_dir(directory) -> List[DraftFileInfo]:
    """Находит draft_info.json / draft_content.json в папке проекта."""
    folder = Path(directory).expanduser()
    result: List[DraftFileInfo] = []
    if not folder.is_dir():
        return result
    for name in DRAFT_FILE_NAMES:
        candidate = folder / name
        if candidate.is_file():
            info = inspect_draft_file(candidate)
            if info is not None:
                result.append(info)
    return result


def pick_default_draft(infos: List[DraftFileInfo]) -> Optional[DraftFileInfo]:
    """Выбирает самый свежий файл, в котором реально есть таймлайн."""
    usable = [i for i in infos if i.has_tracks and not i.read_error]
    if not usable:
        return infos[0] if infos else None
    usable.sort(key=lambda i: (i.mtime, i.size), reverse=True)
    return usable[0]


def capcut_draft_root_candidates() -> List[Path]:
    """Стандартные папки CapCut с проектами."""
    home = Path.home()
    candidates: List[Path] = []
    if sys.platform == "darwin":
        candidates += [
            home / "Movies/CapCut/User Data/Projects/com.lveditor.draft",
            home / "Movies/CapCut/User Data/Projects",
            home / "Library/Containers/com.lemon.lvpro/Data/Movies/CapCut/User Data/Projects/com.lveditor.draft",
        ]
    elif os.name == "nt":
        local = os.environ.get("LOCALAPPDATA") or str(home / "AppData/Local")
        roaming = os.environ.get("APPDATA") or str(home / "AppData/Roaming")
        bases = [
            Path(local) / "CapCut/User Data/Projects/com.lveditor.draft",
            Path(local) / "CapCut/User Data/Projects",
            Path(local) / "JianyingPro/User Data/Projects/com.lveditor.draft",
            Path(roaming) / "CapCut/User Data/Projects/com.lveditor.draft",
        ]
        candidates += bases
    else:
        candidates += [
            home / ".local/share/CapCut/User Data/Projects/com.lveditor.draft",
            home / ".config/CapCut/User Data/Projects/com.lveditor.draft",
        ]
    # Оставляем только существующие папки.
    seen = set()
    uniq: List[Path] = []
    for path in candidates:
        key = str(path).lower()
        if key in seen or not path.is_dir():
            continue
        seen.add(key)
        uniq.append(path)
    return uniq


def discover_projects(max_items: int = 200) -> List[Path]:
    """Список папок с проектами CapCut (по убыванию даты изменения)."""
    found: List[Path] = []
    for root in capcut_draft_root_candidates():
        if (root / DRAFT_INFO_NAME).is_file() or (root / DRAFT_CONTENT_NAME).is_file():
            found.append(root)
        try:
            children = [p for p in root.iterdir() if p.is_dir()]
        except OSError:
            continue
        for child in children:
            if (child / DRAFT_INFO_NAME).is_file() or (child / DRAFT_CONTENT_NAME).is_file():
                found.append(child)
    uniq = []
    seen = set()
    for path in found:
        key = str(path).resolve()
        if key not in seen:
            seen.add(key)
            uniq.append(path)
    uniq.sort(key=lambda p: _dir_mtime(p), reverse=True)
    return uniq[:max_items]


def _dir_mtime(path: Path) -> float:
    latest = 0.0
    for name in DRAFT_FILE_NAMES:
        f = path / name
        try:
            latest = max(latest, f.stat().st_mtime)
        except OSError:
            pass
    return latest


def format_mtime(ts: float) -> str:
    try:
        return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))
    except (OverflowError, ValueError, OSError):
        return "—"


class DraftProject:
    """Загруженный проект CapCut."""

    def __init__(self, path, data: dict, style: str, fingerprint: Tuple[float, int]):
        self.path = Path(path)
        self.data = data
        self.style = style
        self._fingerprint = fingerprint
        self.audios: Dict[str, dict] = {}
        self.videos: Dict[str, dict] = {}
        self._build_indexes()

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls, path) -> "DraftProject":
        path = Path(path)
        raw = path.read_bytes()
        stat = path.stat()
        text = _decode(raw)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DraftError(
                "Не удалось прочитать JSON (%s). Убедитесь, что выбран файл проекта CapCut." % exc
            )
        if not isinstance(data, dict):
            raise DraftError("Файл проекта имеет неожиданный формат (ожидался JSON-объект).")
        if not isinstance(data.get("tracks"), list):
            raise DraftError(
                "В файле нет раздела «tracks» — это не файл таймлайна CapCut.\n"
                "Выберите draft_info.json или draft_content.json внутри папки проекта."
            )
        style = "compact" if '"id":"' in text[:200] else "spaced"
        return cls(path, data, style, (stat.st_mtime, stat.st_size))

    def _build_indexes(self):
        materials = self.data.get("materials") or {}
        for item in materials.get("audios") or []:
            if isinstance(item, dict) and item.get("id"):
                self.audios[item["id"]] = item
        for item in materials.get("videos") or []:
            if isinstance(item, dict) and item.get("id"):
                self.videos[item["id"]] = item

    # ------------------------------------------------------------------ info
    @property
    def tracks(self) -> List[dict]:
        return [t for t in self.data.get("tracks", []) if isinstance(t, dict)]

    def audio_name(self, material_id: str) -> str:
        material = self.audios.get(material_id) or {}
        return str(material.get("name") or material.get("path") or "")

    def video_name(self, material_id: str) -> str:
        material = self.videos.get(material_id) or {}
        name = material.get("material_name") or material.get("name")
        if not name:
            path = str(material.get("path") or "")
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
        return str(name or "")

    # ------------------------------------------------------------------ save
    def _current_fingerprint(self) -> Tuple[float, int]:
        stat = self.path.stat()
        return (stat.st_mtime, stat.st_size)

    def is_changed_on_disk(self) -> bool:
        try:
            return self._current_fingerprint() != self._fingerprint
        except OSError:
            return True

    def backups(self) -> List[Path]:
        pattern = self.path.name + ".backup-*.json"
        result = sorted(self.path.parent.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
        return result

    def make_backup(self, reason: str = "manual") -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name("%s.backup-%s.json" % (self.path.name, stamp))
        counter = 1
        while backup.exists():
            counter += 1
            backup = self.path.with_name(
                "%s.backup-%s-%d.json" % (self.path.name, stamp, counter)
            )
        shutil.copy2(self.path, backup)
        return backup

    def save(self, create_backup: bool = True) -> Optional[Path]:
        if self.is_changed_on_disk():
            raise DraftChangedError(
                "Файл проекта изменился на диске после загрузки.\n"
                "Закройте CapCut (или нажмите «Анализировать» заново) и повторите."
            )
        backup = None
        if create_backup:
            backup = self.make_backup()
        if self.style == "compact":
            text = json.dumps(self.data, ensure_ascii=False, separators=(",", ":"))
        else:
            text = json.dumps(self.data, ensure_ascii=False, separators=(", ", ": "))
        tmp = self.path.with_name(self.path.name + ".tmp-%d" % os.getpid())
        try:
            with open(tmp, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            os.replace(tmp, self.path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        self._fingerprint = self._current_fingerprint()
        return backup

    def reload(self):
        fresh = DraftProject.load(self.path)
        self.data = fresh.data
        self.style = fresh.style
        self._fingerprint = fresh._fingerprint
        self._build_indexes()


def latest_backup(path) -> Optional[Path]:
    path = Path(path)
    items = sorted(
        path.parent.glob(path.name + ".backup-*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return items[0] if items else None


def restore_backup(backup_path, target_path) -> None:
    backup_path = Path(backup_path)
    target_path = Path(target_path)
    if not backup_path.is_file():
        raise DraftError("Файл резервной копии не найден: %s" % backup_path)
    shutil.copy2(backup_path, target_path)
