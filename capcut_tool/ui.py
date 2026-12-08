"""Графический интерфейс (Tkinter, без внешних зависимостей)."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import List, Optional

from . import APP_NAME, __version__
from . import config as app_config
from . import core
from .preset import default_config
from .project import (
    DRAFT_FILE_NAMES,
    DraftError,
    DraftProject,
    discover_projects,
    format_mtime,
    restore_backup,
    scan_project_dir,
    pick_default_draft,
)

ACCENT = "#2f6feb"
ACCENT_DARK = "#2255c4"
DANGER = "#c0392b"
OK_GREEN = "#1e7d43"
MUTED = "#6b7280"


def _make_spinbox(parent, **kwargs):
    """ttk.Spinbox есть не во всех сборках Tk — при необходимости откатываемся."""
    try:
        return ttk.Spinbox(parent, **kwargs)
    except tk.TclError:
        return tk.Spinbox(parent, **kwargs)


def _open_folder(path: Path) -> None:
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        elif os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:  # pragma: no cover - зависит от ОС
        messagebox.showerror(APP_NAME, "Не удалось открыть папку:\n%s" % exc)


# --------------------------------------------------------------------- диалоги
class BaseDialog(tk.Toplevel):
    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        self.body = ttk.Frame(self, padding=14)
        self.body.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _e: self._cancel())

    def _finish(self):
        self.grab_set()
        self.wait_window(self)

    def _center(self):
        self.update_idletasks()
        parent = self.master
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
        except Exception:
            px = py = 100
            pw = ph = 800
        w, h = self.winfo_width(), self.winfo_height()
        x = max(0, px + (pw - w) // 2)
        y = max(0, py + (ph - h) // 3)
        self.geometry("+%d+%d" % (x, y))

    def _cancel(self):
        self.result = None
        self.destroy()


class AudioRuleDialog(BaseDialog):
    def __init__(self, parent, rule: Optional[dict] = None):
        editing = rule is not None
        super().__init__(parent, "Изменить правило звука" if editing else "Добавить правило звука")
        rule = rule or {}
        self.sound_var = tk.StringVar(value=rule.get("sound", ""))
        self.action_var = tk.StringVar(
            value="Удалить клип" if rule.get("action") == "delete" else "Установить громкость"
        )
        db_value = rule.get("db")
        self.db_var = tk.StringVar(value="" if db_value is None else "%.2f" % float(db_value))
        self.note_var = tk.StringVar(value=rule.get("note", ""))
        self.enabled_var = tk.BooleanVar(value=bool(rule.get("enabled", True)))

        body = self.body
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="Имя файла звука:").grid(row=0, column=0, sticky="w", pady=4)
        sound_entry = ttk.Entry(body, textvariable=self.sound_var, width=52)
        sound_entry.grid(row=0, column=1, columnspan=2, sticky="ew", pady=4)
        ttk.Label(
            body,
            text="Можно указать имя из PDF. Варианты обрезки (_0_87, _0_114 …)\n"
            "считаются тем же звуком автоматически.",
            foreground=MUTED,
            justify="left",
        ).grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Label(body, text="Действие:").grid(row=2, column=0, sticky="w", pady=4)
        action_box = ttk.Combobox(
            body,
            textvariable=self.action_var,
            state="readonly",
            values=("Установить громкость", "Удалить клип"),
            width=24,
        )
        action_box.grid(row=2, column=1, columnspan=2, sticky="w", pady=4)

        ttk.Label(body, text="Громкость, дБ:").grid(row=3, column=0, sticky="w", pady=4)
        self.db_spin = _make_spinbox(
            body, from_=-60.0, to=12.0, increment=0.5, textvariable=self.db_var, width=10
        )
        self.db_spin.grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(body, text="например −17.5", foreground=MUTED).grid(
            row=3, column=2, sticky="w", padx=(8, 0)
        )

        ttk.Label(body, text="Комментарий:").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Entry(body, textvariable=self.note_var, width=52).grid(
            row=4, column=1, columnspan=2, sticky="ew", pady=4
        )

        ttk.Checkbutton(body, text="Правило включено", variable=self.enabled_var).grid(
            row=5, column=1, sticky="w", pady=(6, 0)
        )

        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Отмена", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="Сохранить", style="Accent.TButton", command=self._save).pack(
            side="right", padx=(0, 8)
        )

        self.action_var.trace_add("write", lambda *_a: self._sync_action())
        self._sync_action()
        sound_entry.focus_set()
        self._center()
        self._finish()

    def _sync_action(self):
        is_delete = self.action_var.get() == "Удалить клип"
        try:
            self.db_spin.configure(state="disabled" if is_delete else "normal")
        except tk.TclError:
            pass

    def _save(self):
        sound = self.sound_var.get().strip()
        if not sound:
            messagebox.showwarning(APP_NAME, "Укажите имя файла звука.", parent=self)
            return
        action = "delete" if self.action_var.get() == "Удалить клип" else "set"
        db = None
        if action == "set":
            text = self.db_var.get().replace(",", ".").strip()
            try:
                db = float(text)
            except ValueError:
                messagebox.showwarning(
                    APP_NAME, "Громкость должна быть числом, например -17.5.", parent=self
                )
                return
            if db < -80 or db > 30:
                messagebox.showwarning(
                    APP_NAME, "Слишком экстремальное значение громкости.", parent=self
                )
                return
        self.result = {
            "sound": sound,
            "action": action,
            "db": db,
            "enabled": bool(self.enabled_var.get()),
            "note": self.note_var.get().strip(),
        }
        self.destroy()


class ScaleRuleDialog(BaseDialog):
    TYPE_LABELS = [
        ("regex", "regex — регулярное выражение"),
        ("contains", "contains — содержит текст"),
        ("glob", "glob — маска (* и ?)"),
        ("all", "all — все видео"),
    ]

    def __init__(self, parent, rule: Optional[dict] = None):
        editing = rule is not None
        super().__init__(parent, "Изменить правило масштаба" if editing else "Добавить правило масштаба")
        rule = rule or {}
        self.name_var = tk.StringVar(value=rule.get("name", "HUD-футаж"))
        rtype = (rule.get("type") or "regex").lower()
        self.type_var = tk.StringVar(
            value=dict(self.TYPE_LABELS).get(rtype, self.TYPE_LABELS[0][1])
        )
        self.pattern_var = tk.StringVar(
            value=rule.get("pattern", r"(?:^|[^a-z0-9])(?:hud|hub)[ _\-]?\d+")
        )
        self.percent_var = tk.StringVar(value="%.1f" % float(rule.get("percent", 125.0)))
        self.enabled_var = tk.BooleanVar(value=bool(rule.get("enabled", True)))

        body = self.body
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="Название правила:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(body, textvariable=self.name_var, width=48).grid(
            row=0, column=1, sticky="ew", pady=4
        )

        ttk.Label(body, text="Тип правила:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(
            body,
            textvariable=self.type_var,
            state="readonly",
            values=[label for _key, label in self.TYPE_LABELS],
            width=36,
        ).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(body, text="Шаблон:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(body, textvariable=self.pattern_var, width=48).grid(
            row=2, column=1, sticky="ew", pady=4
        )
        ttk.Label(
            body,
            text="Регулярное выражение ищется в имени файла. По умолчанию ловит\n"
            "имена вида hud_3_0.mp4, hub_14_0.mp4, hud_36_0.mp4.",
            foreground=MUTED,
            justify="left",
        ).grid(row=3, column=1, sticky="w", pady=(0, 8))

        ttk.Label(body, text="Масштаб, %:").grid(row=4, column=0, sticky="w", pady=4)
        _make_spinbox(
            body, from_=10.0, to=500.0, increment=1.0, textvariable=self.percent_var, width=10
        ).grid(row=4, column=1, sticky="w", pady=4)

        ttk.Checkbutton(body, text="Правило включено", variable=self.enabled_var).grid(
            row=5, column=1, sticky="w", pady=(6, 0)
        )

        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(buttons, text="Отмена", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="Сохранить", style="Accent.TButton", command=self._save).pack(
            side="right", padx=(0, 8)
        )
        self._center()
        self._finish()

    def _save(self):
        name = self.name_var.get().strip() or "Правило масштаба"
        label_to_key = {label: key for key, label in self.TYPE_LABELS}
        rtype = label_to_key.get(self.type_var.get(), "regex")
        pattern = self.pattern_var.get().strip()
        if rtype != "all" and not pattern:
            messagebox.showwarning(APP_NAME, "Укажите шаблон имени файла.", parent=self)
            return
        text = self.percent_var.get().replace(",", ".").strip()
        try:
            percent = float(text)
        except ValueError:
            messagebox.showwarning(APP_NAME, "Масштаб должен быть числом, например 125.", parent=self)
            return
        if percent <= 0 or percent > 1000:
            messagebox.showwarning(APP_NAME, "Недопустимое значение масштаба.", parent=self)
            return
        self.result = {
            "name": name,
            "type": rtype,
            "pattern": pattern,
            "percent": percent,
            "enabled": bool(self.enabled_var.get()),
        }
        self.destroy()


class ProjectChooserDialog(BaseDialog):
    def __init__(self, parent, projects: List[Path]):
        super().__init__(parent, "Проекты CapCut")
        self.projects = projects
        self.selected: Optional[Path] = None
        body = self.body
        body.columnconfigure(0, weight=1)
        ttk.Label(
            body,
            text="Найденные проекты (сначала самые свежие). Двойной клик — выбрать:",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        frame = ttk.Frame(body)
        frame.grid(row=1, column=0, sticky="nsew")
        self.listbox = tk.Listbox(frame, height=16, width=86, activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.listbox.yview)
        scroll.pack(side="right", fill="y")
        self.listbox.configure(yscrollcommand=scroll.set)
        for path in projects:
            modified = format_mtime(self._mtime(path))
            self.listbox.insert("end", "%s    —    %s" % (path.name, modified))
        if projects:
            self.listbox.selection_set(0)
        self.listbox.bind("<Double-Button-1>", lambda _e: self._ok())
        buttons = ttk.Frame(body)
        buttons.grid(row=2, column=0, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Отмена", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="Выбрать", style="Accent.TButton", command=self._ok).pack(
            side="right", padx=(0, 8)
        )
        self._center()
        self._finish()

    @staticmethod
    def _mtime(path: Path) -> float:
        latest = 0.0
        for name in DRAFT_FILE_NAMES:
            try:
                latest = max(latest, (path / name).stat().st_mtime)
            except OSError:
                pass
        return latest

    def _ok(self):
        selection = self.listbox.curselection()
        if not selection:
            return
        self.selected = self.projects[selection[0]]
        self.destroy()


# -------------------------------------------------------------------- главное окно
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("%s %s" % (APP_NAME, __version__))
        self.geometry("1180x820")
        self.minsize(980, 660)

        self.config_data = app_config.load_config()
        self.project: Optional[DraftProject] = None
        self.project_dir: Optional[Path] = None
        self.draft_infos = []
        self.plan: Optional[core.Plan] = None
        self._stale = True

        self.path_var = tk.StringVar()
        self.draft_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Выберите папку проекта CapCut.")
        self.summary_var = tk.StringVar(value="")
        self.backup_var = tk.BooleanVar(value=bool(self.config_data["options"].get("create_backup", True)))
        self.locked_var = tk.BooleanVar(value=bool(self.config_data["options"].get("warn_if_locked", True)))

        self._setup_style()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(120, self._autoload)

    # ------------------------------------------------------------------ style
    def _setup_style(self):
        style = ttk.Style(self)
        for theme in ("clam", "vista", "default"):
            try:
                if theme in style.theme_names():
                    style.theme_use(theme)
                    break
            except tk.TclError:
                continue
        default_bg = style.lookup("TFrame", "background") or "#f0f0f0"
        self._bg = default_bg
        style.configure("Treeview", rowheight=26)
        style.configure("Treeview.Heading", font=("TkDefaultFont", 10, "bold"))
        style.configure("Accent.TButton", padding=(14, 7))
        style.map(
            "Accent.TButton",
            background=[("!disabled", ACCENT), ("active", ACCENT_DARK), ("disabled", "#a8b9dd")],
            foreground=[("!disabled", "white"), ("disabled", "#f2f4f8")],
        )
        style.configure("Title.TLabel", font=("TkDefaultFont", 13, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Danger.TLabel", foreground=DANGER)
        style.configure("Ok.TLabel", foreground=OK_GREEN)

    # --------------------------------------------------------------------- ui
    def _build_ui(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(10, 0))

        self._build_project_tab()
        self._build_audio_tab()
        self._build_scale_tab()
        self._build_help_tab()

        self.status_label = ttk.Label(
            self, textvariable=self.status_var, anchor="w", padding=(12, 6)
        )
        self.status_label.pack(side="bottom", fill="x")

    # ------------------------------------------------------------- project tab
    def _build_project_tab(self):
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="  Проект и запуск  ")
        tab.columnconfigure(0, weight=1)

        path_row = ttk.Frame(tab)
        path_row.grid(row=0, column=0, sticky="ew")
        path_row.columnconfigure(1, weight=1)
        ttk.Label(path_row, text="Папка проекта CapCut:").grid(row=0, column=0, padx=(0, 8))
        self.path_entry = ttk.Entry(path_row, textvariable=self.path_var)
        self.path_entry.grid(row=0, column=1, sticky="ew")
        self.path_entry.bind("<Return>", lambda _e: self.load_from_entry())
        ttk.Button(path_row, text="Обзор…", command=self.choose_directory).grid(
            row=0, column=2, padx=(8, 0)
        )
        ttk.Button(path_row, text="Найти проекты…", command=self.show_projects).grid(
            row=0, column=3, padx=(6, 0)
        )

        self.draft_frame = ttk.LabelFrame(tab, text="Файл проекта", padding=8)
        self.draft_frame.grid(row=1, column=0, sticky="ew", pady=(10, 0))

        buttons = ttk.Frame(tab)
        buttons.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.analyze_btn = ttk.Button(buttons, text="Анализировать", command=self.analyze)
        self.analyze_btn.pack(side="left")
        self.apply_btn = ttk.Button(
            buttons,
            text="Применить изменения",
            style="Accent.TButton",
            command=self.apply_changes,
            state="disabled",
        )
        self.apply_btn.pack(side="left", padx=(8, 0))
        ttk.Button(buttons, text="Восстановить из бэкапа…", command=self.restore_dialog).pack(
            side="left", padx=(18, 0)
        )
        ttk.Button(buttons, text="Открыть папку", command=self.open_project_folder).pack(
            side="left", padx=(6, 0)
        )
        ttk.Checkbutton(
            buttons, text="Резервная копия", variable=self.backup_var, command=self._save_options
        ).pack(side="right")
        ttk.Checkbutton(
            buttons,
            text="Предупреждать, если открыт CapCut",
            variable=self.locked_var,
            command=self._save_options,
        ).pack(side="right", padx=(0, 10))

        self.summary_label = ttk.Label(tab, textvariable=self.summary_var, style="Title.TLabel")
        self.summary_label.grid(row=3, column=0, sticky="w", pady=(12, 2))
        self.hint_label = ttk.Label(
            tab,
            text="Сначала «Анализировать» — ниже появится список изменений. Запись в проект происходит только по кнопке «Применить изменения».",
            style="Muted.TLabel",
        )
        self.hint_label.grid(row=4, column=0, sticky="w", pady=(0, 4))

        preview = ttk.LabelFrame(tab, text="План изменений", padding=6)
        preview.grid(row=5, column=0, sticky="nsew", pady=(6, 0))
        tab.rowconfigure(5, weight=3)
        preview.columnconfigure(0, weight=1)
        preview.rowconfigure(0, weight=1)

        columns = ("kind", "track", "clip", "time", "old", "new")
        self.preview_tree = ttk.Treeview(
            preview, columns=columns, show="headings", selectmode="browse"
        )
        headings = {
            "kind": ("Тип", 110, "w"),
            "track": ("Дорожка", 90, "w"),
            "clip": ("Клип / звук", 430, "w"),
            "time": ("Таймкод", 110, "w"),
            "old": ("Было", 110, "e"),
            "new": ("Стало", 120, "e"),
        }
        for key, (title, width, anchor) in headings.items():
            self.preview_tree.heading(key, text=title)
            self.preview_tree.column(key, width=width, anchor=anchor, stretch=(key == "clip"))
        self.preview_tree.tag_configure("volume", foreground="#1450b5")
        self.preview_tree.tag_configure("scale", foreground="#1e7d43")
        self.preview_tree.tag_configure("delete", foreground=DANGER)
        yscroll = ttk.Scrollbar(preview, orient="vertical", command=self.preview_tree.yview)
        xscroll = ttk.Scrollbar(preview, orient="horizontal", command=self.preview_tree.xview)
        self.preview_tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.preview_tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")

        log_frame = ttk.LabelFrame(tab, text="Журнал", padding=6)
        log_frame.grid(row=6, column=0, sticky="nsew", pady=(8, 0))
        tab.rowconfigure(6, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_text = tk.Text(log_frame, height=7, wrap="word", state="disabled", relief="flat")
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.grid(row=0, column=0, sticky="nsew")
        log_scroll.grid(row=0, column=1, sticky="ns")
        self.log_text.tag_configure("error", foreground=DANGER)
        self.log_text.tag_configure("ok", foreground=OK_GREEN)
        self.log_text.tag_configure("muted", foreground=MUTED)

    # --------------------------------------------------------------- audio tab
    def _build_audio_tab(self):
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="  Звуки  ")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        info = ttk.Label(
            tab,
            text="Громкость хранится в дБ, как в PDF. Один звук может встречаться много раз — правило применится ко всем его клипам. Двойной клик — изменить.",
            style="Muted.TLabel",
        )
        info.grid(row=0, column=0, sticky="w", pady=(0, 8))

        frame = ttk.Frame(tab)
        frame.grid(row=1, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        columns = ("enabled", "sound", "action", "db", "matches", "note")
        self.audio_tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        headings = {
            "enabled": ("Вкл", 44, "center"),
            "sound": ("Файл звука", 420, "w"),
            "action": ("Действие", 150, "w"),
            "db": ("Громкость", 100, "e"),
            "matches": ("Найдено", 80, "center"),
            "note": ("Комментарий", 320, "w"),
        }
        for key, (title, width, anchor) in headings.items():
            self.audio_tree.heading(key, text=title)
            self.audio_tree.column(key, width=width, anchor=anchor, stretch=(key in ("sound", "note")))
        self.audio_tree.tag_configure("disabled", foreground="#9aa0a6")
        self.audio_tree.tag_configure("zero", foreground=DANGER)
        self.audio_tree.tag_configure("delete", foreground=DANGER)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=self.audio_tree.yview)
        self.audio_tree.configure(yscrollcommand=yscroll.set)
        self.audio_tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        self.audio_tree.bind("<Double-Button-1>", lambda _e: self.edit_audio_rule())
        self.audio_tree.bind("<space>", lambda _e: self.toggle_audio_rule())

        toolbar = ttk.Frame(tab)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(toolbar, text="Добавить", command=self.add_audio_rule).pack(side="left")
        ttk.Button(toolbar, text="Изменить", command=self.edit_audio_rule).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Удалить", command=self.delete_audio_rule).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Вверх", command=lambda: self.move_audio_rule(-1)).pack(side="left", padx=(18, 0))
        ttk.Button(toolbar, text="Вниз", command=lambda: self.move_audio_rule(1)).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Экспорт пресета…", command=self.export_preset).pack(side="right")
        ttk.Button(toolbar, text="Импорт пресета…", command=self.import_preset).pack(side="right", padx=(0, 6))
        ttk.Button(toolbar, text="Вернуть пресет из PDF", command=self.reset_preset).pack(side="right", padx=(0, 18))

    # --------------------------------------------------------------- scale tab
    def _build_scale_tab(self):
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="  Масштаб футажа  ")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        info = ttk.Label(
            tab,
            text="Правила по имени файла. По умолчанию всё, что похоже на hud_3_0 / hub_14_0 / hud_36_0, получает масштаб 125%.",
            style="Muted.TLabel",
        )
        info.grid(row=0, column=0, sticky="w", pady=(0, 8))

        frame = ttk.Frame(tab)
        frame.grid(row=1, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        columns = ("enabled", "name", "type", "pattern", "percent", "matches")
        self.scale_tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse")
        headings = {
            "enabled": ("Вкл", 44, "center"),
            "name": ("Название", 260, "w"),
            "type": ("Тип", 110, "w"),
            "pattern": ("Шаблон имени", 400, "w"),
            "percent": ("Масштаб", 100, "e"),
            "matches": ("Найдено", 80, "center"),
        }
        for key, (title, width, anchor) in headings.items():
            self.scale_tree.heading(key, text=title)
            self.scale_tree.column(key, width=width, anchor=anchor, stretch=(key in ("name", "pattern")))
        self.scale_tree.tag_configure("disabled", foreground="#9aa0a6")
        self.scale_tree.tag_configure("zero", foreground=DANGER)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=self.scale_tree.yview)
        self.scale_tree.configure(yscrollcommand=yscroll.set)
        self.scale_tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        self.scale_tree.bind("<Double-Button-1>", lambda _e: self.edit_scale_rule())
        self.scale_tree.bind("<space>", lambda _e: self.toggle_scale_rule())

        toolbar = ttk.Frame(tab)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(toolbar, text="Добавить", command=self.add_scale_rule).pack(side="left")
        ttk.Button(toolbar, text="Изменить", command=self.edit_scale_rule).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Удалить", command=self.delete_scale_rule).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Вверх", command=lambda: self.move_scale_rule(-1)).pack(side="left", padx=(18, 0))
        ttk.Button(toolbar, text="Вниз", command=lambda: self.move_scale_rule(1)).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Вернуть пресет 125%", command=self.reset_preset).pack(side="right")

    # ---------------------------------------------------------------- help tab
    def _build_help_tab(self):
        tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(tab, text="  Справка  ")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        text = tk.Text(tab, wrap="word", relief="flat", padx=6, pady=6, cursor="arrow")
        scroll = ttk.Scrollbar(tab, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        text.insert(
            "1.0",
            """Как пользоваться

1. Закройте CapCut. Программа не сможет аккуратно записать файл, пока проект открыт.
   (Кнопка «Применить изменения» предупредит, если рядом с проектом есть файл .locked.)

2. Нажмите «Обзор…» и выберите папку проекта CapCut — ту, в которой лежат
   draft_info.json и папка assets. Обычно:
     macOS: ~/Movies/CapCut/User Data/Projects/com.lveditor.draft/<проект>
     Windows: %LOCALAPPDATA%\\CapCut\\User Data\\Projects\\com.lveditor.draft\\<проект>
   Кнопка «Найти проекты…» находит их автоматически.

3. Вкладка «Звуки» — таблица громкости в дБ. Значения из PDF уже заполнены.
   Двойной клик по строке меняет правило. «Найдено» показывает, сколько клипов
   этого звука есть в выбранном проекте.

4. Вкладка «Масштаб футажа» — правила для HUD-видео (hud_3_0, hub_14_0, hud_36_0…).
   По умолчанию таким клипам ставится масштаб 125%.

5. Нажмите «Анализировать». Внизу появится точный список изменений:
   что, где, было → стало. В проект пока ничего не записывается.

6. Нажмите «Применить изменения». Перед записью автоматически создаётся
   резервная копия рядом с файлом проекта:
       draft_info.json.backup-ГГГГММДД-ЧЧММСС.json
   Кнопка «Восстановить из бэкапа…» вернёт файл из копии.

7. Откройте проект в CapCut и проверьте результат.

Важно

• Один и тот же звук ищется по имени. Хвосты вида _0_60 / _0_87 / _0_114
  считаются одним и тем же звуком — правило применяется ко всем вариантам.
• Если звук в PDF указан дважды с разной громкостью, в пресете стоит
  более позднее значение (стр. 3 PDF). Это можно изменить на вкладке «Звуки».
• «Удалить клип» убирает клипы этого звука из таймлайна, сами файлы
  из папки assets не удаляются.
• Громкость в файле проекта хранится как линейный коэффициент,
  программа пересчитывает дБ по формуле 10^(дБ/20) — так же, как CapCut.
""",
        )
        text.configure(state="disabled")

    # ------------------------------------------------------------------ config
    def _save_options(self):
        self.config_data["options"]["create_backup"] = bool(self.backup_var.get())
        self.config_data["options"]["warn_if_locked"] = bool(self.locked_var.get())
        app_config.save_config(self.config_data)

    def _save_config(self):
        app_config.save_config(self.config_data)

    def _autoload(self):
        last = self.config_data.get("last_project") or ""
        if last and Path(last).is_dir():
            self.load_project_dir(Path(last), silent=True)
            return
        projects = discover_projects()
        if projects:
            self.path_var.set(str(projects[0]))
            self.log("Найден проект CapCut: %s" % projects[0])
            self.load_project_dir(projects[0], silent=True)
        else:
            self.log("Проект не выбран. Укажите папку проекта CapCut.", "muted")

    # -------------------------------------------------------------------- logs
    def log(self, message: str, tag: str = ""):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n", tag)
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_status(self, text: str):
        self.status_var.set(text)

    # ----------------------------------------------------------------- project
    def choose_directory(self):
        initial = self.project_dir or Path.home()
        selected = filedialog.askdirectory(
            title="Выберите папку проекта CapCut", initialdir=str(initial)
        )
        if selected:
            self.load_project_dir(Path(selected))

    def load_from_entry(self):
        text = self.path_var.get().strip()
        if text:
            self.load_project_dir(Path(text).expanduser())

    def show_projects(self):
        projects = discover_projects()
        if not projects:
            messagebox.showinfo(
                APP_NAME,
                "Стандартные папки CapCut не найдены.\n"
                "Нажмите «Обзор…» и укажите папку проекта вручную.",
                parent=self,
            )
            return
        dialog = ProjectChooserDialog(self, projects)
        if dialog.selected:
            self.load_project_dir(dialog.selected)

    def load_project_dir(self, directory: Path, silent: bool = False, draft_name: str = ""):
        directory = Path(directory).expanduser()
        if not directory.is_dir():
            if not silent:
                messagebox.showerror(APP_NAME, "Папка не найдена:\n%s" % directory, parent=self)
            return
        infos = scan_project_dir(directory)
        if not infos:
            if not silent:
                messagebox.showerror(
                    APP_NAME,
                    "В этой папке нет draft_info.json или draft_content.json.\n\n"
                    "Выберите папку самого проекта (внутри com.lveditor.draft).",
                    parent=self,
                )
            return
        self.project_dir = directory
        self.draft_infos = infos
        self.path_var.set(str(directory))
        chosen = None
        if draft_name:
            for info in infos:
                if info.path.name == draft_name:
                    chosen = info
                    break
        if chosen is None:
            chosen = pick_default_draft(infos)
        self._render_draft_choices(chosen)
        if chosen is not None:
            self._open_draft(chosen)
        self.config_data["last_project"] = str(directory)
        self._save_config()

    def _render_draft_choices(self, chosen):
        for child in self.draft_frame.winfo_children():
            child.destroy()
        if not self.draft_infos:
            ttk.Label(self.draft_frame, text="Файлы проекта не найдены.", style="Danger.TLabel").pack(
                anchor="w"
            )
            return
        for info in self.draft_infos:
            text = "%s — видео: %d, аудио: %d — изменён %s" % (
                info.path.name,
                info.video_segments,
                info.audio_segments,
                format_mtime(info.mtime),
            )
            if info.read_error:
                text = "%s — ошибка чтения" % info.path.name
            radio = ttk.Radiobutton(
                self.draft_frame,
                text=text,
                value=info.path.name,
                variable=self.draft_var,
                command=lambda p=info.path: self._open_draft_path(p),
            )
            radio.pack(anchor="w")
            if info.read_error:
                radio.state(["disabled"])
        if chosen is not None:
            self.draft_var.set(chosen.path.name)

    def _open_draft_path(self, path: Path):
        for info in self.draft_infos:
            if info.path == path:
                self._open_draft(info)

    def _open_draft(self, info):
        if info.read_error:
            messagebox.showerror(APP_NAME, info.read_error, parent=self)
            return
        try:
            self.project = DraftProject.load(info.path)
        except DraftError as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=self)
            self.project = None
            return
        self.plan = None
        self._stale = True
        self.preview_tree.delete(*self.preview_tree.get_children())
        self.summary_var.set("")
        self.apply_btn.configure(state="disabled")
        self._set_status(
            "Проект: %s — видео: %d, аудио: %d"
            % (info.path.name, info.video_segments, info.audio_segments)
        )
        self.log("Открыт проект: %s" % info.path, "ok")
        self._refresh_rule_views()
        self.after(50, self.analyze)

    def open_project_folder(self):
        if self.project_dir:
            _open_folder(self.project_dir)
        elif self.project:
            _open_folder(self.project.path.parent)

    # ------------------------------------------------------------------ analyze
    def analyze(self):
        if self.project is None:
            messagebox.showinfo(
                APP_NAME, "Сначала выберите папку проекта CapCut.", parent=self
            )
            return
        if self.project.is_changed_on_disk():
            try:
                self.project.reload()
                self.log("Файл проекта изменился на диске — перечитан заново.", "muted")
            except Exception as exc:
                messagebox.showerror(APP_NAME, "Не удалось перечитать проект:\n%s" % exc, parent=self)
                return
        try:
            plan = core.analyze(
                self.project,
                self.config_data.get("audio_rules", []),
                self.config_data.get("scale_rules", []),
            )
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Ошибка анализа проекта:\n%s" % exc, parent=self)
            return
        self.plan = plan
        self._stale = False
        self._fill_preview(plan)
        self._refresh_rule_views()
        self.summary_var.set(plan.summary_text())
        self.apply_btn.configure(state="normal" if plan.total else "disabled")
        for warning in plan.warnings:
            self.log("Внимание: " + warning, "muted")
        self.log(
            "Анализ: %d изменений (громкость %d, масштаб %d, удаление %d)."
            % (
                plan.total,
                plan.count("volume"),
                plan.count("scale"),
                plan.count("delete"),
            ),
            "ok" if plan.total else "",
        )
        self._set_status(
            "Анализ завершён: %d изменений. Ничего не записано." % plan.total
        )

    def _fill_preview(self, plan: core.Plan):
        tree = self.preview_tree
        tree.delete(*tree.get_children())
        for change in plan.changes[:5000]:
            tree.insert(
                "",
                "end",
                values=(
                    change.category_label,
                    change.track_label,
                    change.clip_name,
                    core.format_timecode(change.start_us),
                    change.old_display(),
                    change.new_display(),
                ),
                tags=(change.category,),
            )
        if len(plan.changes) > 5000:
            tree.insert("", "end", values=("…", "", "показаны первые 5000 строк", "", "", ""))

    # -------------------------------------------------------------------- apply
    def apply_changes(self):
        if self.project is None:
            return
        if self.plan is None or self._stale:
            self.analyze()
            if self.plan is None:
                return
        plan = self.plan
        if not plan.changes:
            messagebox.showinfo(APP_NAME, "Изменений нет — всё уже соответствует правилам.", parent=self)
            return

        locked = (self.project.path.parent / ".locked").exists()
        warning = ""
        if locked and self.locked_var.get():
            warning = (
                "\n\nВ папке проекта есть файл .locked — возможно, проект открыт в CapCut.\n"
                "Лучше закрыть CapCut, иначе он может перезаписать изменения."
            )
        message = (
            "Будет изменено: %d\n\n"
            "• громкость: %d клипов\n"
            "• масштаб: %d клипов\n"
            "• удаление: %d клипов\n\n"
            "Файл: %s\n\n"
            "Будет создана резервная копия. Продолжить?"
            % (
                plan.total,
                plan.count("volume"),
                plan.count("scale"),
                plan.count("delete"),
                self.project.path.name,
            )
            + warning
        )
        if not messagebox.askyesno(APP_NAME, message, parent=self, icon="warning"):
            return
        try:
            result = core.apply_plan(
                self.project, plan, create_backup=bool(self.backup_var.get())
            )
        except DraftError as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=self)
            return
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Не удалось записать проект:\n%s" % exc, parent=self)
            return

        self.log(
            "Записано: %d правок, удалено клипов: %d."
            % (result.changes_applied, result.clips_deleted),
            "ok",
        )
        if result.backup:
            self.log("Резервная копия: %s" % result.backup, "muted")
        if result.skipped:
            self.log("Пропущено клипов (не найдены): %d" % result.skipped, "error")
        messagebox.showinfo(
            APP_NAME,
            "Готово.\n\n"
            "Правок: %d\nУдалено клипов: %d\n\n"
            "Резервная копия:\n%s\n\n"
            "Теперь откройте проект в CapCut."
            % (
                result.changes_applied,
                result.clips_deleted,
                result.backup or "не создавалась",
            ),
            parent=self,
        )
        self.analyze()

    def restore_dialog(self):
        if self.project is None:
            messagebox.showinfo(APP_NAME, "Сначала выберите проект.", parent=self)
            return
        backups = self.project.backups()
        if not backups:
            messagebox.showinfo(APP_NAME, "Резервных копий для этого файла нет.", parent=self)
            return
        dialog = BackupDialog(self, backups)
        if dialog.selected is None:
            return
        if not messagebox.askyesno(
            APP_NAME,
            "Заменить текущий файл резервной копией?\n\n%s\n→ %s"
            % (dialog.selected.name, self.project.path.name),
            parent=self,
        ):
            return
        try:
            restore_backup(dialog.selected, self.project.path)
            self.project.reload()
            self.log("Восстановлено из копии: %s" % dialog.selected.name, "ok")
            messagebox.showinfo(APP_NAME, "Файл восстановлен из резервной копии.", parent=self)
            self.analyze()
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Не удалось восстановить:\n%s" % exc, parent=self)

    # ------------------------------------------------------------------- rules
    def _refresh_rule_views(self):
        self._refresh_audio_rules()
        self._refresh_scale_rules()

    def _matches_text(self, rule_id: str) -> str:
        if self.plan is None or self._stale:
            return ""
        return str(self.plan.matches_for(rule_id))

    def _refresh_audio_rules(self):
        tree = self.audio_tree
        tree.delete(*tree.get_children())
        for rule in self.config_data.get("audio_rules", []):
            rid = str(rule.get("id"))
            action = rule.get("action") or "set"
            if action == "delete":
                action_text = "Удалить клип"
                db_text = "—"
            else:
                action_text = "Громкость"
                try:
                    db_text = "%+.1f дБ" % float(rule.get("db"))
                except (TypeError, ValueError):
                    db_text = "—"
            tags = []
            if not rule.get("enabled", True):
                tags.append("disabled")
            if action == "delete":
                tags.append("delete")
            if self.plan is not None and not self._stale and self.plan.matches_for(rid) == 0:
                tags.append("zero")
            tree.insert(
                "",
                "end",
                iid=rid,
                values=(
                    "✓" if rule.get("enabled", True) else "",
                    rule.get("sound", ""),
                    action_text,
                    db_text,
                    self._matches_text(rid),
                    rule.get("note", ""),
                ),
                tags=tuple(tags),
            )

    def _refresh_scale_rules(self):
        tree = self.scale_tree
        tree.delete(*tree.get_children())
        for rule in self.config_data.get("scale_rules", []):
            rid = str(rule.get("id"))
            tags = []
            if not rule.get("enabled", True):
                tags.append("disabled")
            if self.plan is not None and not self._stale and self.plan.matches_for(rid) == 0:
                tags.append("zero")
            tree.insert(
                "",
                "end",
                iid=rid,
                values=(
                    "✓" if rule.get("enabled", True) else "",
                    rule.get("name", ""),
                    rule.get("type", "regex"),
                    rule.get("pattern", ""),
                    "%.1f%%" % float(rule.get("percent", 125.0)),
                    self._matches_text(rid),
                ),
                tags=tuple(tags),
            )

    def _selected_audio_rule(self):
        selection = self.audio_tree.selection()
        if not selection:
            return None, None
        rid = selection[0]
        for index, rule in enumerate(self.config_data.get("audio_rules", [])):
            if str(rule.get("id")) == rid:
                return index, rule
        return None, None

    def add_audio_rule(self):
        dialog = AudioRuleDialog(self)
        if dialog.result:
            rule = dialog.result
            rule["id"] = uuid.uuid4().hex
            self.config_data.setdefault("audio_rules", []).append(rule)
            self._rules_changed()

    def edit_audio_rule(self):
        index, rule = self._selected_audio_rule()
        if rule is None:
            messagebox.showinfo(APP_NAME, "Выберите правило в таблице.", parent=self)
            return
        dialog = AudioRuleDialog(self, rule)
        if dialog.result:
            updated = dialog.result
            updated["id"] = rule["id"]
            self.config_data["audio_rules"][index] = updated
            self._rules_changed()

    def delete_audio_rule(self):
        index, rule = self._selected_audio_rule()
        if rule is None:
            return
        if messagebox.askyesno(
            APP_NAME, "Удалить правило для «%s»?" % rule.get("sound", ""), parent=self
        ):
            del self.config_data["audio_rules"][index]
            self._rules_changed()

    def toggle_audio_rule(self):
        index, rule = self._selected_audio_rule()
        if rule is None:
            return
        rule["enabled"] = not rule.get("enabled", True)
        self._rules_changed(refresh_only=True)

    def move_audio_rule(self, delta: int):
        index, rule = self._selected_audio_rule()
        if rule is None:
            return
        rules = self.config_data["audio_rules"]
        target = index + delta
        if target < 0 or target >= len(rules):
            return
        rules[index], rules[target] = rules[target], rules[index]
        self._rules_changed()
        self.audio_tree.selection_set(str(rules[target].get("id")))
        self.audio_tree.see(str(rules[target].get("id")))

    def _selected_scale_rule(self):
        selection = self.scale_tree.selection()
        if not selection:
            return None, None
        rid = selection[0]
        for index, rule in enumerate(self.config_data.get("scale_rules", [])):
            if str(rule.get("id")) == rid:
                return index, rule
        return None, None

    def add_scale_rule(self):
        dialog = ScaleRuleDialog(self)
        if dialog.result:
            rule = dialog.result
            rule["id"] = uuid.uuid4().hex
            self.config_data.setdefault("scale_rules", []).append(rule)
            self._rules_changed()

    def edit_scale_rule(self):
        index, rule = self._selected_scale_rule()
        if rule is None:
            messagebox.showinfo(APP_NAME, "Выберите правило в таблице.", parent=self)
            return
        dialog = ScaleRuleDialog(self, rule)
        if dialog.result:
            updated = dialog.result
            updated["id"] = rule["id"]
            self.config_data["scale_rules"][index] = updated
            self._rules_changed()

    def delete_scale_rule(self):
        index, rule = self._selected_scale_rule()
        if rule is None:
            return
        if messagebox.askyesno(
            APP_NAME, "Удалить правило «%s»?" % rule.get("name", ""), parent=self
        ):
            del self.config_data["scale_rules"][index]
            self._rules_changed()

    def toggle_scale_rule(self):
        index, rule = self._selected_scale_rule()
        if rule is None:
            return
        rule["enabled"] = not rule.get("enabled", True)
        self._rules_changed(refresh_only=True)

    def move_scale_rule(self, delta: int):
        index, rule = self._selected_scale_rule()
        if rule is None:
            return
        rules = self.config_data["scale_rules"]
        target = index + delta
        if target < 0 or target >= len(rules):
            return
        rules[index], rules[target] = rules[target], rules[index]
        self._rules_changed()
        self.scale_tree.selection_set(str(rules[target].get("id")))
        self.scale_tree.see(str(rules[target].get("id")))

    def _rules_changed(self, refresh_only: bool = False):
        self._save_config()
        self._stale = True
        self.apply_btn.configure(state="disabled")
        if self.plan is not None:
            self.summary_var.set("Настройки изменились — нажмите «Анализировать».")
        self._refresh_rule_views()

    def reset_preset(self):
        if not messagebox.askyesno(
            APP_NAME,
            "Вернуть встроенный пресет из PDF?\nТекущие правила звука и масштаба будут заменены.",
            parent=self,
        ):
            return
        fresh = default_config()
        self.config_data["audio_rules"] = fresh["audio_rules"]
        self.config_data["scale_rules"] = fresh["scale_rules"]
        self._rules_changed()
        self.log("Пресет из PDF восстановлен.", "ok")

    def export_preset(self):
        path = filedialog.asksaveasfilename(
            title="Экспорт пресета",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="capcut_preset.json",
        )
        if not path:
            return
        try:
            app_config.export_preset(path, self.config_data)
            self.log("Пресет сохранён: %s" % path, "ok")
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Не удалось сохранить пресет:\n%s" % exc, parent=self)

    def import_preset(self):
        path = filedialog.askopenfilename(
            title="Импорт пресета", filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")]
        )
        if not path:
            return
        try:
            data = app_config.import_preset(path)
        except Exception as exc:
            messagebox.showerror(APP_NAME, "Не удалось прочитать пресет:\n%s" % exc, parent=self)
            return
        self.config_data["audio_rules"] = data["audio_rules"]
        self.config_data["scale_rules"] = data["scale_rules"]
        self._rules_changed()
        self.log("Пресет загружен: %s" % path, "ok")

    # ------------------------------------------------------------------- close
    def _on_close(self):
        self._save_options()
        self.destroy()


class BackupDialog(BaseDialog):
    def __init__(self, parent, backups):
        super().__init__(parent, "Резервные копии")
        self.backups = backups
        self.selected = None
        body = self.body
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text="Выберите копию для восстановления:").grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        self.listbox = tk.Listbox(body, height=14, width=80, activestyle="none")
        self.listbox.grid(row=1, column=0, sticky="nsew")
        for backup in backups:
            self.listbox.insert(
                "end",
                "%s    —    %.1f КБ" % (backup.name, backup.stat().st_size / 1024.0),
            )
        if backups:
            self.listbox.selection_set(0)
        self.listbox.bind("<Double-Button-1>", lambda _e: self._ok())
        buttons = ttk.Frame(body)
        buttons.grid(row=2, column=0, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Отмена", command=self._cancel).pack(side="right")
        ttk.Button(buttons, text="Восстановить", style="Accent.TButton", command=self._ok).pack(
            side="right", padx=(0, 8)
        )
        self._center()
        self._finish()

    def _ok(self):
        selection = self.listbox.curselection()
        if not selection:
            return
        self.selected = self.backups[selection[0]]
        self.destroy()


def main():
    try:
        app = App()
    except tk.TclError as exc:
        sys.stderr.write(
            "Не удалось запустить графический интерфейс: %s\n"
            "Установите Python с поддержкой Tkinter (python.org) или запустите CLI.\n" % exc
        )
        raise SystemExit(1)
    app.mainloop()


if __name__ == "__main__":  # pragma: no cover
    main()
