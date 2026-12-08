"""Командная строка (для автоматизации и проверки).

Примеры:
    python -m capcut_tool.cli list-projects
    python -m capcut_tool.cli analyze --project "путь/к/проекту"
    python -m capcut_tool.cli apply --project "путь/к/проекту" --yes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import APP_NAME, __version__
from . import config as app_config
from . import core
from .project import (
    DraftError,
    DraftProject,
    discover_projects,
    format_mtime,
    latest_backup,
    pick_default_draft,
    restore_backup,
    scan_project_dir,
)


def _load(project_path: str, draft_name: str = "") -> DraftProject:
    directory = Path(project_path).expanduser()
    if directory.is_file():
        return DraftProject.load(directory)
    infos = scan_project_dir(directory)
    if not infos:
        raise SystemExit("В папке нет draft_info.json / draft_content.json: %s" % directory)
    if draft_name:
        for info in infos:
            if info.path.name == draft_name:
                return DraftProject.load(info.path)
    chosen = pick_default_draft(infos)
    return DraftProject.load(chosen.path)


def _print_plan(plan: core.Plan):
    print(plan.summary_text())
    print("Проект: %s" % plan.project_path)
    if plan.warnings:
        print("\nПредупреждения:")
        for warning in plan.warnings:
            print("  - %s" % warning)
    if plan.changes:
        print("\n%-12s %-10s %-9s %-45s %-12s %s" % ("Тип", "Дорожка", "Таймкод", "Клип", "Было", "Стало"))
        for change in plan.changes:
            name = change.clip_name
            if len(name) > 43:
                name = "…" + name[-42:]
            print(
                "%-12s %-10s %-9s %-45s %-12s %s"
                % (
                    change.category_label,
                    change.track_label,
                    core.format_timecode(change.start_us),
                    name,
                    change.old_display(),
                    change.new_display(),
                )
            )


def cmd_list_projects(_args) -> int:
    projects = discover_projects()
    if not projects:
        print("Проекты CapCut не найдены.")
        return 1
    for path in projects:
        infos = scan_project_dir(path)
        info = pick_default_draft(infos)
        stamp = format_mtime(info.mtime) if info else "—"
        print("%s  (%s)" % (path, stamp))
    return 0


def cmd_analyze(args) -> int:
    config = app_config.load_config()
    project = _load(args.project, args.draft)
    plan = core.analyze(project, config["audio_rules"], config["scale_rules"])
    if args.json:
        payload = {
            "project": plan.project_path,
            "summary": plan.summary_text(),
            "warnings": plan.warnings,
            "changes": [
                {
                    "category": c.category,
                    "track": c.track_label,
                    "clip": c.clip_name,
                    "start": c.start_us,
                    "old": c.old_value,
                    "new": c.new_value,
                }
                for c in plan.changes
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_plan(plan)
    return 0


def cmd_apply(args) -> int:
    config = app_config.load_config()
    project = _load(args.project, args.draft)
    plan = core.analyze(project, config["audio_rules"], config["scale_rules"])
    _print_plan(plan)
    if not plan.changes:
        return 0
    if not args.yes:
        answer = input("\nПрименить изменения? [y/N] ").strip().lower()
        if answer not in ("y", "yes", "д", "да"):
            print("Отменено.")
            return 0
    result = core.apply_plan(project, plan, create_backup=not args.no_backup)
    print(
        "\nГотово: правок %d, удалено клипов %d."
        % (result.changes_applied, result.clips_deleted)
    )
    if result.backup:
        print("Резервная копия: %s" % result.backup)
    return 0


def cmd_restore(args) -> int:
    project = _load(args.project, args.draft)
    backup = Path(args.backup) if args.backup else latest_backup(project.path)
    if backup is None:
        print("Резервные копии не найдены.")
        return 1
    restore_backup(backup, project.path)
    print("Восстановлено: %s -> %s" % (backup, project.path))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="capcut-tool",
        description="%s %s — громкость звуков и масштаб HUD-футажа в проектах CapCut."
        % (APP_NAME, __version__),
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("list-projects", help="найти проекты CapCut").set_defaults(func=cmd_list_projects)

    p_analyze = sub.add_parser("analyze", help="показать план изменений без записи")
    p_analyze.add_argument("--project", required=True)
    p_analyze.add_argument("--draft", default="", help="draft_info.json или draft_content.json")
    p_analyze.add_argument("--json", action="store_true")
    p_analyze.set_defaults(func=cmd_analyze)

    p_apply = sub.add_parser("apply", help="применить изменения")
    p_apply.add_argument("--project", required=True)
    p_apply.add_argument("--draft", default="")
    p_apply.add_argument("--yes", action="store_true", help="без подтверждения")
    p_apply.add_argument("--no-backup", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    p_restore = sub.add_parser("restore", help="восстановить из резервной копии")
    p_restore.add_argument("--project", required=True)
    p_restore.add_argument("--draft", default="")
    p_restore.add_argument("--backup", default="")
    p_restore.set_defaults(func=cmd_restore)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except DraftError as exc:
        print("Ошибка: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
