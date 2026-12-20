# SPDX-License-Identifier: GPL-3.0-or-later
"""Main application window."""

import os
import platform
import queue
import shutil
import subprocess
import threading
import uuid
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Dict, List, Optional

from PIL import Image, ImageTk
from serial.tools.list_ports import comports

from library.log import logger

from ..constants import (
    ALL_PRESETS_GROUP,
    DEFAULT_INTERVAL,
    DEFAULT_SASH_RATIO,
    DEFAULT_WINDOW_SIZE,
    INTERVAL_RANGE,
    MIN_WINDOW_SIZE,
    PORT_AUTO,
    PREVIEW_BOX_SIZE,
)
from ..events import (
    BrightnessApplied,
    Connected,
    ExitRequested,
    FrameDisplayed,
    PresetDamaged,
    RestoreWindow,
    RotationError,
    RotationStopped,
)
from ..models import ImagePreset, PresetGroup
from ..logging_setup import get_log_directory
from ..rotation import RotationWorker
from ..store import PresetStore
from ..tray import TrayController
from .editor import ImagePresetEditor
from .widgets import HoverTooltip, center_window, clamp_window_geometry


class ImageRotator:
    def __init__(self, root: tk.Tk, store: Optional[PresetStore] = None):
        self.root = root
        self.root.withdraw()
        self.root.title("图灵智显 - 图片预设轮换")
        self.root.geometry(f"{DEFAULT_WINDOW_SIZE[0]}x{DEFAULT_WINDOW_SIZE[1]}")
        self.root.minsize(*MIN_WINDOW_SIZE)
        self.root.resizable(True, True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.store = store or PresetStore()
        self.presets = self.store.load()
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.brightness_save_after_id = None
        self.poll_after_id = None
        self._destroyed = False
        self.current_brightness = int(self.store.settings.get("brightness", 50))
        self.worker = None
        self.exit_when_stopped = False
        self.pending_error = None
        self.preview_image = None
        self.preview_source_image = None
        self.preview_placeholder = "选择一个预设"
        self.last_import_directory = self.store.last_import_directory
        self.tray = TrayController(self.events)
        self.clipboard_preset_ids: List[str] = []
        self.drag_select_anchor = None
        self.marquee_start = None
        self.marquee_base_selection = set()
        self.marquee_edges = []
        self.item_drag_start = None
        self.item_drag_pending = False
        self.item_drag_active = False
        self.item_drag_ids = []
        self.drop_indicator = None
        self.group_names: Dict[str, str] = {ALL_PRESETS_GROUP: ALL_PRESETS_GROUP}
        self._last_window_geometry = None
        self._last_sash_ratio = float(
            self.store.settings.get("sash_ratio", DEFAULT_SASH_RATIO)
        )
        self._geometry_tracking = False

        saved_group_name = ALL_PRESETS_GROUP
        selected_group_id = self.store.settings.get("selected_group")
        if selected_group_id:
            for group in self.store.groups:
                if group.identifier == selected_group_id:
                    saved_group_name = group.name
                    break

        self.interval_var = tk.StringVar(
            value=str(self.store.settings.get("interval", DEFAULT_INTERVAL))
        )
        self.port_var = tk.StringVar(
            value=str(self.store.settings.get("port", PORT_AUTO))
        )
        self.brightness_var = tk.IntVar(value=self.current_brightness)
        self.brightness_value_var = tk.StringVar(value=f"{self.current_brightness}%")
        self.group_var = tk.StringVar(value=saved_group_name)
        self.status_var = tk.StringVar(value="导入图片并保存预设后，即可开始轮换。")
        self.current_var = tk.StringVar(value="无预设")
        self.count_var = tk.StringVar(value="")

        self._build_ui()
        self._refresh_ports()
        self._refresh_presets()
        self._restore_window_geometry()
        self.root.deiconify()
        self._geometry_tracking = True
        self.root.bind("<Configure>", self._on_root_configure, add="+")
        self.root.after(150, self._restore_sash_ratio)
        self.root.after(100, self._poll_events)
        self.root.after(150, self._show_load_warnings)

        broken_count = sum(1 for preset in self.presets if preset.broken_reason)
        if broken_count:
            self.status_var.set(
                f"发现 {broken_count} 个损坏预设；它们会显示为灰色并在轮换时自动跳过。"
            )

    def _restore_window_geometry(self):
        geometry = self.store.settings.get("window_geometry")
        if isinstance(geometry, dict):
            screen_x = self.root.winfo_vrootx()
            screen_y = self.root.winfo_vrooty()
            screen_width = self.root.winfo_vrootwidth()
            screen_height = self.root.winfo_vrootheight()
            if screen_width <= 1 or screen_height <= 1:
                screen_x = 0
                screen_y = 0
                screen_width = self.root.winfo_screenwidth()
                screen_height = self.root.winfo_screenheight()
            width, height, x, y = clamp_window_geometry(
                int(geometry["width"]),
                int(geometry["height"]),
                int(geometry["x"]),
                int(geometry["y"]),
                MIN_WINDOW_SIZE[0],
                MIN_WINDOW_SIZE[1],
                screen_x,
                screen_y,
                screen_width,
                screen_height,
            )
            self.root.geometry(f"{width}x{height}+{x}+{y}")
        else:
            center_window(self.root)

    def _restore_sash_ratio(self):
        width = self.content_paned.winfo_width()
        if width <= 1:
            return
        ratio = float(self.store.settings.get("sash_ratio", DEFAULT_SASH_RATIO))
        self._last_sash_ratio = ratio
        self.content_paned.sashpos(0, int(width * ratio))

    def _remember_sash_ratio(self, event=None):
        try:
            width = self.content_paned.winfo_width()
            position = self.content_paned.sashpos(0)
        except (tk.TclError, IndexError):
            return
        if width > 1 and 0 < position < width:
            self._last_sash_ratio = position / width

    def _on_root_configure(self, event=None):
        if (
            not self._geometry_tracking
            or event is None
            or event.widget is not self.root
            or self.root.state() != "normal"
        ):
            return
        if (
            event.width < MIN_WINDOW_SIZE[0]
            or event.height < MIN_WINDOW_SIZE[1]
        ):
            return
        self._last_window_geometry = {
            "x": self.root.winfo_x(),
            "y": self.root.winfo_y(),
            "width": event.width,
            "height": event.height,
        }

    def _show_load_warnings(self):
        if not self.store.load_warnings:
            return
        for warning in self.store.load_warnings:
            logger.warning("Preset load warning: %s", warning)
        shown = self.store.load_warnings[:10]
        extra = len(self.store.load_warnings) - len(shown)
        text = "\n".join(shown)
        if extra > 0:
            text += f"\n……另有 {extra} 条警告，详见日志。"
        messagebox.showwarning(
            "部分预设记录无法读取",
            "以下记录已忽略，其他预设仍可正常使用：\n\n" + text,
            parent=self.root,
        )

    def _build_ui(self):
        frame = ttk.Frame(self.root, padding=14)
        frame.pack(fill=tk.BOTH, expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        group_controls = ttk.LabelFrame(frame, text="预设组", padding=(8, 6))
        group_controls.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(group_controls, text="轮换内容：").pack(side=tk.LEFT)
        self.group_combo = ttk.Combobox(
            group_controls,
            textvariable=self.group_var,
            state="readonly",
            width=24,
        )
        self.group_combo.pack(side=tk.LEFT, padx=(6, 8))
        self.group_combo.bind("<<ComboboxSelected>>", self._group_changed)
        self.create_group_button = ttk.Button(
            group_controls,
            text="新建组",
            command=self._create_group,
        )
        self.create_group_button.pack(side=tk.LEFT)
        self.add_group_button = ttk.Button(
            group_controls,
            text="加入现有组",
            command=self._add_selection_to_group,
        )
        self.add_group_button.pack(side=tk.LEFT, padx=(8, 0))
        self.delete_group_button = ttk.Button(
            group_controls,
            text="删除当前组",
            command=self._delete_group,
        )
        self.delete_group_button.pack(side=tk.LEFT, padx=(8, 0))

        content = self.content_paned = ttk.Panedwindow(frame, orient=tk.HORIZONTAL)
        content.grid(row=1, column=0, sticky="nsew")
        self.content_paned.bind(
            "<ButtonRelease-1>",
            self._remember_sash_ratio,
            add="+",
        )

        list_heading = ttk.Frame(content)
        ttk.Label(list_heading, text="预设列表").pack(side=tk.LEFT)
        info_icon = tk.Canvas(
            list_heading,
            width=18,
            height=18,
            highlightthickness=0,
            cursor="question_arrow",
        )
        info_icon.pack(side=tk.LEFT, padx=(5, 0))
        info_icon.create_oval(2, 2, 16, 16, outline="#666666", width=1)
        info_icon.create_text(
            9,
            9,
            text="i",
            fill="#555555",
            font=("Segoe UI", 9, "bold"),
        )
        HoverTooltip(
            info_icon,
            "框选：从预设文字/文件名以外的空白处拖出选框。\n"
            "重排：拖动预设文字；多个已选预设会一起移动并调整轮换顺序。\n"
            "间隔多选：按住 Ctrl 并逐项点击。\n"
            "Ctrl+A 可全选，右键可打开更多预设操作。",
        )
        list_frame = ttk.LabelFrame(
            content,
            text="",
            labelwidget=list_heading,
            padding=8,
        )
        content.add(list_frame, weight=3)
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.preset_tree = ttk.Treeview(
            list_frame,
            columns=("name", "source"),
            show="headings",
            selectmode="extended",
            height=10,
        )
        self.preset_tree.heading("name", text="预设名称")
        self.preset_tree.heading("source", text="来源图片")
        self.preset_tree.column(
            "name", width=280, minwidth=140, stretch=True, anchor=tk.W
        )
        self.preset_tree.column(
            "source", width=280, minwidth=140, stretch=True, anchor=tk.W
        )
        self.preset_tree.tag_configure("damaged", foreground="#8c8c8c")
        self.preset_tree.grid(row=0, column=0, sticky="nsew")
        self.preset_tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.preset_tree.bind("<ButtonPress-1>", self._begin_tree_drag)
        self.preset_tree.bind("<B1-Motion>", self._drag_tree_selection)
        self.preset_tree.bind("<ButtonRelease-1>", self._end_tree_drag)
        self.preset_tree.bind("<Button-3>", self._show_preset_menu)
        self.preset_tree.bind("<Control-a>", self._select_all)
        self.preset_tree.bind("<Control-A>", self._select_all)
        self.preset_tree.bind("<Control-c>", self._copy_selected)
        self.preset_tree.bind("<Control-C>", self._copy_selected)
        self.preset_tree.bind("<Control-v>", self._paste_selected)
        self.preset_tree.bind("<Control-V>", self._paste_selected)
        self.preset_tree.bind("<Button-1>", self._allow_heading_resize, add="+")
        self.root.bind_all("<Control-a>", self._select_all_if_list_focused, add="+")
        self.root.bind_all("<Control-A>", self._select_all_if_list_focused, add="+")
        self.marquee_edges = [
            tk.Frame(self.preset_tree, background="#1683ff", takefocus=False)
            for _ in range(4)
        ]
        self.drop_indicator = tk.Frame(
            self.preset_tree,
            background="#1683ff",
            takefocus=False,
        )

        scrollbar = ttk.Scrollbar(
            list_frame,
            orient=tk.VERTICAL,
            command=self.preset_tree.yview,
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.preset_tree.configure(yscrollcommand=scrollbar.set)

        list_controls = ttk.Frame(list_frame)
        list_controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.import_button = ttk.Button(
            list_controls,
            text="导入图片并编辑…",
            command=self._import_image,
        )
        self.import_button.pack(side=tk.LEFT)
        self.delete_button = ttk.Button(
            list_controls,
            text="删除选中预设",
            command=self._delete_selected,
            state=tk.DISABLED,
        )
        self.delete_button.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Label(list_controls, textvariable=self.count_var, width=22).pack(
            side=tk.RIGHT
        )

        preview_frame = ttk.LabelFrame(content, text="预设预览", padding=8)
        content.add(preview_frame, weight=1)
        self.main_preview_canvas = tk.Canvas(
            preview_frame,
            width=PREVIEW_BOX_SIZE[0],
            height=PREVIEW_BOX_SIZE[1],
            background="#202020",
            highlightthickness=0,
        )
        self.main_preview_canvas.pack(fill=tk.BOTH, expand=True)
        self.main_preview_canvas.bind("<Configure>", self._redraw_main_preview)
        self.main_preview_canvas.create_text(
            PREVIEW_BOX_SIZE[0] // 2,
            PREVIEW_BOX_SIZE[1] // 2,
            text="选择一个预设",
            fill="#dddddd",
            width=160,
        )
        self.preview_name_label = ttk.Label(
            preview_frame,
            textvariable=self.current_var,
            width=26,
            anchor=tk.CENTER,
        )
        self.preview_name_label.pack(fill=tk.X, pady=(8, 0))

        options = ttk.Frame(frame)
        options.grid(row=2, column=0, sticky="ew", pady=(12, 8))
        ttk.Label(options, text="切换间隔（秒，5–86400）：").pack(side=tk.LEFT)
        self.interval_entry = ttk.Spinbox(
            options,
            from_=5,
            to=86400,
            increment=5,
            textvariable=self.interval_var,
            width=8,
        )
        self.interval_entry.pack(side=tk.LEFT, padx=(6, 18))
        self.interval_entry.bind("<FocusOut>", self._save_interval_setting)
        self.interval_entry.bind("<Return>", self._save_interval_setting)
        self.interval_entry.bind("<KP_Enter>", self._save_interval_setting)
        ttk.Label(options, text="端口：").pack(side=tk.LEFT)
        self.port_combo = ttk.Combobox(
            options,
            textvariable=self.port_var,
            state="readonly",
            width=12,
        )
        self.port_combo.pack(side=tk.LEFT, padx=(6, 6))
        self.port_combo.bind("<<ComboboxSelected>>", self._save_port_setting)
        self.refresh_button = ttk.Button(
            options,
            text="刷新",
            command=self._refresh_ports,
            width=6,
        )
        self.refresh_button.pack(side=tk.LEFT)
        ttk.Label(options, text="屏幕：320 × 480").pack(side=tk.RIGHT)

        brightness_frame = ttk.Frame(frame)
        brightness_frame.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(brightness_frame, text="屏幕亮度：").pack(side=tk.LEFT)
        self.brightness_scale = ttk.Scale(
            brightness_frame,
            from_=0,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self.brightness_var,
            command=self._brightness_changed,
            length=200,
        )
        self.brightness_scale.pack(side=tk.LEFT, padx=(6, 8))
        ttk.Label(
            brightness_frame,
            textvariable=self.brightness_value_var,
            width=5,
            anchor=tk.E,
        ).pack(side=tk.LEFT)
        ttk.Label(
            brightness_frame,
            text="高亮度可能导致屏幕发热",
        ).pack(side=tk.LEFT, padx=(14, 0))

        controls = ttk.Frame(frame)
        controls.grid(row=4, column=0, sticky="ew", pady=(0, 6))
        self.start_button = ttk.Button(
            controls,
            text="开始轮换",
            command=self._start,
        )
        self.start_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(
            controls,
            text="停止",
            command=self._stop,
            state=tk.DISABLED,
        )
        self.stop_button.pack(side=tk.LEFT, padx=(8, 0))
        self.settings_button = ttk.Button(
            controls,
            text="设置…",
            command=self._open_settings,
        )
        self.settings_button.pack(side=tk.LEFT, padx=(8, 0))
        self.exit_button = ttk.Button(
            controls,
            text="退出程序",
            command=self._exit_app,
        )
        self.exit_button.pack(side=tk.LEFT, padx=(8, 0))

        ttk.Label(
            frame,
            textvariable=self.status_var,
            width=100,
        ).grid(row=5, column=0, sticky="w")

    def _brightness_changed(self, value):
        level = max(0, min(100, int(round(float(value)))))
        self.brightness_value_var.set(f"{level}%")
        if self.worker is not None:
            self.worker.request_brightness(level)
        if self.brightness_save_after_id is not None:
            self.root.after_cancel(self.brightness_save_after_id)
        self.brightness_save_after_id = self.root.after(
            500,
            self._save_brightness_setting,
        )

    def _save_brightness_setting(self):
        self.brightness_save_after_id = None
        previous = self.store.settings.get("brightness", 50)
        self.store.settings["brightness"] = int(self.brightness_var.get())
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.settings["brightness"] = previous
            self.status_var.set(f"亮度已调整，但无法保存设置：{exc}")

    def _refresh_ports(self):
        ports = sorted({port.device for port in comports()})
        values = [PORT_AUTO] + ports
        self.port_combo["values"] = values
        if self.port_var.get() not in values:
            self.port_var.set(PORT_AUTO)
        current = self.port_var.get()
        if self.store.settings.get("port") != current:
            self.store.settings["port"] = current

    def _save_port_setting(self, event=None):
        port = self.port_var.get()
        previous = self.store.settings.get("port", PORT_AUTO)
        if port == previous:
            return
        self.store.settings["port"] = port
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.settings["port"] = previous
            self.status_var.set(f"无法保存端口设置：{exc}")

    def _save_interval_setting(self, event=None):
        try:
            interval = int(self.interval_var.get())
        except (TypeError, ValueError):
            return
        if not INTERVAL_RANGE[0] <= interval <= INTERVAL_RANGE[1]:
            return
        previous = self.store.settings.get("interval", DEFAULT_INTERVAL)
        if interval == previous:
            return
        self.store.settings["interval"] = interval
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.settings["interval"] = previous
            self.status_var.set(f"无法保存切换间隔：{exc}")

    def _remember_selected_group(self):
        group = self._selected_group()
        value = group.identifier if group is not None else None
        previous = self.store.settings.get("selected_group")
        if value == previous:
            return
        self.store.settings["selected_group"] = value
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.settings["selected_group"] = previous
            self.status_var.set(f"无法保存预设组设置：{exc}")

    def _update_count_label(self):
        children = self.preset_tree.get_children()
        by_id = {preset.identifier: preset for preset in self.presets}
        broken = sum(
            1
            for preset_id in children
            if by_id.get(preset_id) is not None
            and by_id[preset_id].broken_reason
        )
        if broken:
            self.count_var.set(f"{len(children)} 个预设（{broken} 个损坏）")
        else:
            self.count_var.set(f"{len(children)} 个预设")

    def _set_preset_damaged(self, preset: ImagePreset, reason: str):
        preset.broken_reason = reason
        if self.preset_tree.exists(preset.identifier):
            self.preset_tree.item(preset.identifier, tags=("damaged",))
        self._update_count_label()
        logger.warning("Preset %s is damaged: %s", preset.name, reason)

    def _revalidate_presets(self, presets: List[ImagePreset]):
        changed = False
        for preset in presets:
            previous = preset.broken_reason
            reason = self.store.refresh_preset_health(preset)
            if reason != previous:
                changed = True
            if self.preset_tree.exists(preset.identifier):
                self.preset_tree.item(
                    preset.identifier,
                    tags=("damaged",) if reason else (),
                )
        if changed:
            self._update_count_label()
        return changed

    def _refresh_presets(self, selected_id=None):
        self.group_names = {
            ALL_PRESETS_GROUP: ALL_PRESETS_GROUP,
            **{group.name: group.identifier for group in self.store.groups},
        }
        selected_group = self._selected_group()
        presets_by_id = {preset.identifier: preset for preset in self.presets}
        if selected_group is None:
            visible_presets = self.presets
        else:
            visible_presets = [
                presets_by_id[preset_id]
                for preset_id in dict.fromkeys(selected_group.preset_ids)
                if preset_id in presets_by_id
            ]
        group_values = list(self.group_names)
        self.group_combo["values"] = group_values
        if self.group_var.get() not in group_values:
            self.group_var.set(ALL_PRESETS_GROUP)

        self.preset_tree.delete(*self.preset_tree.get_children())
        for preset in visible_presets:
            self.preset_tree.insert(
                "",
                tk.END,
                iid=preset.identifier,
                values=(preset.name, Path(preset.source).name),
                tags=("damaged",) if preset.broken_reason else (),
            )

        self._update_count_label()
        self.start_button.configure(
            state=tk.NORMAL
            if self.preset_tree.get_children() and self.worker is None
            else tk.DISABLED
        )
        self.delete_button.configure(state=tk.DISABLED)
        self.delete_group_button.configure(
            state=tk.DISABLED if selected_group is None or self.worker else tk.NORMAL
        )
        selection_state = (
            tk.DISABLED if self.worker or not self.preset_tree.get_children() else tk.NORMAL
        )
        self.create_group_button.configure(state=selection_state)
        self.add_group_button.configure(state=selection_state)

        if selected_id and self.preset_tree.exists(selected_id):
            self.preset_tree.selection_set(selected_id)
            self.preset_tree.focus(selected_id)
        else:
            current_selection = [
                preset_id
                for preset_id in self.preset_tree.selection()
                if self.preset_tree.exists(preset_id)
            ]
            if current_selection:
                self.preset_tree.selection_set(current_selection)
            else:
                self.current_var.set("尚未选择预设")
                self._set_main_preview(None, "当前没有预设")
                self.preview_image = None
        if self.preset_tree.selection():
            self._selection_changed()

    def _selected_group(self):
        group_id = self.group_names.get(self.group_var.get())
        if group_id is None:
            return None
        return next((group for group in self.store.groups if group.identifier == group_id), None)

    def _can_edit(self) -> bool:
        if self.worker is not None:
            self.status_var.set("轮换进行中，请先停止轮换再修改预设。")
            return False
        return True

    def _group_changed(self, event=None):
        if self.worker is not None:
            return
        self._refresh_presets()
        self._remember_selected_group()

    def _selection_changed(self, event=None):
        selection = self.preset_tree.selection()
        if not selection:
            self.delete_button.configure(state=tk.DISABLED)
            return

        preset = next((item for item in self.presets if item.identifier == selection[0]), None)
        if preset is None:
            return
        self.delete_button.configure(state=tk.DISABLED if self.worker else tk.NORMAL)
        self.current_var.set(preset.name[:24])
        if preset.broken_reason:
            self._set_main_preview(
                None,
                f"预设已损坏\n{preset.broken_reason}",
            )
            self.preview_image = None
            self.status_var.set(
                f"预设“{preset.name}”已损坏：{preset.broken_reason}轮换时会自动跳过。"
            )
            return
        try:
            with Image.open(self.store.image_path(preset)) as source:
                preview = source.convert("RGB")
            self._set_main_preview(preview)
        except (OSError, ValueError) as exc:
            reason = f"图片无法读取：{exc}"
            self._set_preset_damaged(preset, reason)
            self._set_main_preview(None, f"预设已损坏\n{reason}")
            self.preview_image = None
            self.status_var.set(f"预设“{preset.name}”已损坏：{reason}轮换时会自动跳过。")

    def _set_main_preview(self, image: Optional[Image.Image], text: str = ""):
        self.preview_source_image = image.copy() if image is not None else None
        self.preview_placeholder = text
        self._redraw_main_preview()

    def _redraw_main_preview(self, event=None):
        self.main_preview_canvas.delete("all")
        canvas_width = max(1, self.main_preview_canvas.winfo_width())
        canvas_height = max(1, self.main_preview_canvas.winfo_height())
        if self.preview_source_image is None:
            self.main_preview_canvas.create_text(
                canvas_width // 2,
                canvas_height // 2,
                text=self.preview_placeholder,
                fill="#dddddd",
                width=max(1, canvas_width - 24),
                justify=tk.CENTER,
            )
            self.preview_image = None
            return

        source = self.preview_source_image
        scale = min(canvas_width / source.width, canvas_height / source.height)
        display_size = (
            min(canvas_width, max(1, round(source.width * scale))),
            min(canvas_height, max(1, round(source.height * scale))),
        )
        image = source.resize(display_size, Image.Resampling.LANCZOS)
        self.preview_image = ImageTk.PhotoImage(image)
        self.main_preview_canvas.create_image(
            canvas_width // 2,
            canvas_height // 2,
            image=self.preview_image,
            anchor=tk.CENTER,
        )

    def _begin_tree_drag(self, event):
        if self.worker is not None:
            return "break"
        if self.preset_tree.identify_region(event.x, event.y) in (
            "heading",
            "separator",
        ):
            self.drag_select_anchor = None
            self.marquee_start = None
            self.item_drag_pending = False
            return None

        item = self.preset_tree.identify_row(event.y)
        control = bool(event.state & 0x0004)
        if not item or not self._is_item_text_at(item, event.x):
            self.preset_tree.focus_set()
            self.drag_select_anchor = None
            self.item_drag_start = None
            self.item_drag_pending = False
            self.item_drag_active = False
            self.marquee_start = (event.x, event.y)
            self.marquee_base_selection = (
                set(self.preset_tree.selection()) if control else set()
            )
            if not control:
                self.preset_tree.selection_remove(self.preset_tree.selection())
            self._selection_changed()
            return "break"

        children = list(self.preset_tree.get_children())
        index = children.index(item)
        shift = bool(event.state & 0x0001)
        if shift and self.drag_select_anchor in children:
            start = children.index(self.drag_select_anchor)
            selected = children[min(start, index):max(start, index) + 1]
            self.preset_tree.selection_set(selected)
        elif control:
            current = set(self.preset_tree.selection())
            if item in current:
                current.remove(item)
            else:
                current.add(item)
            self.preset_tree.selection_set(tuple(current))
            self.drag_select_anchor = item
        elif item not in self.preset_tree.selection():
            self.preset_tree.selection_set(item)
            self.drag_select_anchor = item
        else:
            self.drag_select_anchor = item

        self.preset_tree.focus(item)
        self.preset_tree.focus_set()
        self.preset_tree.see(item)
        self.marquee_start = None
        self._hide_marquee()
        self.item_drag_start = (event.x, event.y)
        self.item_drag_pending = bool(self.preset_tree.selection())
        self.item_drag_active = False
        self.item_drag_ids = list(self.preset_tree.selection())
        self._selection_changed()
        return "break"

    def _is_item_text_at(self, item, x):
        column = self.preset_tree.identify_column(x)
        try:
            column_number = int(column[1:])
            if column_number < 1:
                return False
            column_index = column_number - 1
            value = self.preset_tree.item(item, "values")[column_index]
        except (ValueError, IndexError):
            return False
        if not value:
            return False

        cell = self.preset_tree.bbox(item, column)
        if not cell:
            return False
        cell_x, _, cell_width, _ = cell
        font_name = ttk.Style(self.root).lookup("Treeview", "font")
        font = tkfont.nametofont(font_name or "TkDefaultFont")
        text_width = font.measure(str(value))
        anchor = self.preset_tree.column(column, "anchor")
        if anchor == "center":
            text_x = cell_x + (cell_width - text_width) / 2
        elif anchor == "e":
            text_x = cell_x + cell_width - text_width - 8
        else:
            text_x = cell_x + 8
        return text_x <= x <= text_x + text_width

    def _drag_tree_selection(self, event):
        if self.worker is not None:
            return "break"
        if self.marquee_start is not None:
            self._update_marquee(event.x, event.y)
            return "break"
        if self.item_drag_pending:
            start_x, start_y = self.item_drag_start
            if not self.item_drag_active:
                if abs(event.x - start_x) + abs(event.y - start_y) < 5:
                    return "break"
                self.item_drag_active = True
                self.item_drag_ids = list(self.preset_tree.selection())
                self.preset_tree.configure(cursor="fleur")
            self._show_drop_indicator(event.y)
            return "break"
        return None

    def _update_marquee(self, x, y):
        width = self.preset_tree.winfo_width()
        height = self.preset_tree.winfo_height()
        x = max(0, min(x, width))
        y = max(0, min(y, height))
        start_x, start_y = self.marquee_start
        left, right = sorted((start_x, x))
        top, bottom = sorted((start_y, y))
        if right - left >= 2 and bottom - top >= 2:
            self._show_marquee(left, top, right, bottom)
        else:
            self._hide_marquee()

        selected = set(self.marquee_base_selection)
        for item in self.preset_tree.get_children():
            row = self.preset_tree.bbox(item, "#1")
            if not row:
                continue
            row_top, row_bottom = row[1], row[1] + row[3]
            if top < row_bottom and bottom > row_top:
                selected.add(item)
        self.preset_tree.selection_set(tuple(selected))

    def _show_marquee(self, left, top, right, bottom):
        width = max(1, right - left)
        height = max(1, bottom - top)
        edges = (
            (left, top, width, 2),
            (left, max(top, bottom - 2), width, 2),
            (left, top, 2, height),
            (max(left, right - 2), top, 2, height),
        )
        for edge, geometry in zip(self.marquee_edges, edges):
            edge.place(x=geometry[0], y=geometry[1], width=geometry[2], height=geometry[3])
            edge.lift()

    def _hide_marquee(self):
        for edge in self.marquee_edges:
            edge.place_forget()

    def _drop_index(self, y):
        children = list(self.preset_tree.get_children())
        for index, item in enumerate(children):
            row = self.preset_tree.bbox(item, "#1")
            if row and y < row[1] + row[3] / 2:
                return index, row[1]
        if children:
            row = self.preset_tree.bbox(children[-1], "#1")
            if row:
                return len(children), row[1] + row[3]
        return len(children), max(1, self.preset_tree.winfo_height() - 2)

    def _show_drop_indicator(self, y):
        y = max(0, min(y, self.preset_tree.winfo_height()))
        _, line_y = self._drop_index(y)
        self.drop_indicator.place(
            x=0,
            y=max(0, line_y - 1),
            width=max(1, self.preset_tree.winfo_width()),
            height=3,
        )
        self.drop_indicator.lift()

    def _finish_item_drag(self, event):
        if not self._can_edit():
            return
        visible_ids = list(self.preset_tree.get_children())
        moving_ids = [
            preset_id for preset_id in visible_ids
            if preset_id in self.item_drag_ids
        ]
        if not moving_ids:
            return

        y = event.y if event is not None else self.item_drag_start[1]
        target_item = self.preset_tree.identify_row(y)
        if target_item in moving_ids:
            return
        target_index, _ = self._drop_index(y)
        moving_set = set(moving_ids)
        remaining_ids = [
            preset_id for preset_id in visible_ids
            if preset_id not in moving_set
        ]
        removed_before = sum(
            preset_id in moving_set for preset_id in visible_ids[:target_index]
        )
        insert_index = target_index - removed_before
        reordered_ids = (
            remaining_ids[:insert_index]
            + moving_ids
            + remaining_ids[insert_index:]
        )
        if reordered_ids == visible_ids:
            return

        group = self._selected_group()
        if group is not None:
            previous_group_ids = list(group.preset_ids)
            group.preset_ids = reordered_ids
            try:
                self.store.save(self.presets)
            except OSError as exc:
                group.preset_ids = previous_group_ids
                messagebox.showerror("无法调整顺序", str(exc), parent=self.root)
                return
        else:
            previous_presets = self.presets
            presets_by_id = {
                preset.identifier: preset for preset in self.presets
            }
            self.presets = [presets_by_id[preset_id] for preset_id in reordered_ids]
            try:
                self.store.save(self.presets)
            except OSError as exc:
                self.presets = previous_presets
                messagebox.showerror("无法调整顺序", str(exc), parent=self.root)
                return

        self._refresh_presets()
        self.preset_tree.selection_set(moving_ids)
        self.preset_tree.focus(moving_ids[0])
        self._selection_changed()
        self.status_var.set(f"已移动 {len(moving_ids)} 个预设并保存新的轮换顺序。")

    def _end_tree_drag(self, event):
        if self.worker is not None:
            return "break"
        was_marquee = self.marquee_start is not None
        was_item_drag = self.item_drag_active
        if was_item_drag:
            self._finish_item_drag(event)
        self.marquee_start = None
        self.marquee_base_selection = set()
        self._hide_marquee()
        self.drop_indicator.place_forget()
        self.preset_tree.configure(cursor="")
        self.item_drag_start = None
        self.item_drag_pending = False
        self.item_drag_active = False
        self.item_drag_ids = []
        self.drag_select_anchor = None
        self._selection_changed()
        return "break" if was_marquee or was_item_drag else None

    def _allow_heading_resize(self, event):
        if self.preset_tree.identify_region(event.x, event.y) in (
            "heading",
            "separator",
        ):
            return None
        return "break"

    def _show_preset_menu(self, event):
        if self.worker is not None:
            return "break"
        item = self.preset_tree.identify_row(event.y)
        if item and item not in self.preset_tree.selection():
            self.preset_tree.selection_set(item)
            self.preset_tree.focus(item)
        self._selection_changed()
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="全选", command=self._select_all)
        menu.add_command(label="复制预设", command=self._copy_selected)
        menu.add_command(label="粘贴预设副本", command=self._paste_selected)
        menu.add_separator()
        menu.add_command(label="修改预设名称…", command=self._rename_selected)
        menu.add_command(label="打开源文件所在路径", command=self._open_source_folder)
        menu.add_command(label="复制预设名称", command=self._copy_preset_name)
        menu.add_command(label="复制源文件名称", command=self._copy_source_filename)
        menu.add_command(label="复制预设图片文件名称", command=self._copy_preset_filename)
        menu.add_separator()
        menu.add_command(label="新建预设组…", command=self._create_group)
        menu.add_command(label="加入现有预设组…", command=self._add_selection_to_group)
        selected_group = self._selected_group()
        if selected_group is not None and self.preset_tree.selection():
            menu.add_command(
                label="移出当前组",
                command=self._remove_selected_from_group,
                state=tk.DISABLED if self.worker else tk.NORMAL,
            )
        menu.add_separator()
        menu.add_command(label="删除选中预设", command=self._delete_selected)
        menu.tk_popup(event.x_root, event.y_root)
        menu.grab_release()
        return "break"

    def _select_all(self, event=None):
        if self.worker is not None:
            return "break"
        self.preset_tree.selection_set(self.preset_tree.get_children())
        self._selection_changed()
        return "break"

    def _select_all_if_list_focused(self, event=None):
        if self.root.focus_get() is self.preset_tree:
            return self._select_all(event)
        return None

    def _selected_presets(self):
        selected = set(self.preset_tree.selection())
        return [preset for preset in self.presets if preset.identifier in selected]

    def _copy_selected(self, event=None):
        self.clipboard_preset_ids = [
            preset.identifier for preset in self._selected_presets()
        ]
        return "break"

    def _paste_selected(self, event=None):
        if not self._can_edit():
            return "break"
        source_presets = [
            preset
            for preset in self.presets
            if preset.identifier in self.clipboard_preset_ids
        ]
        if not source_presets:
            return "break"
        if any(preset.broken_reason for preset in source_presets):
            messagebox.showerror(
                "无法复制预设",
                "选中的预设中有损坏项，无法复制。",
                parent=self.root,
            )
            return "break"

        clones = []
        created_files = []
        for source in source_presets:
            clone = ImagePreset(
                identifier=uuid.uuid4().hex,
                name=f"{source.name} - 副本",
                source=source.source,
                filename=f"{uuid.uuid4().hex}.png",
                orientation=source.orientation,
            )
            target = self.store.image_path(clone)
            try:
                shutil.copy2(self.store.image_path(source), target)
            except OSError as exc:
                for created in created_files:
                    created.unlink(missing_ok=True)
                messagebox.showerror("复制预设失败", str(exc), parent=self.root)
                return "break"
            created_files.append(target)
            clones.append(clone)

        updated = self.presets + clones
        group = self._selected_group()
        previous_group_ids = list(group.preset_ids) if group else None
        if group:
            group.preset_ids.extend(clone.identifier for clone in clones)
        try:
            self.store.save(updated)
        except OSError as exc:
            if group:
                group.preset_ids = previous_group_ids
            for created in created_files:
                created.unlink(missing_ok=True)
            messagebox.showerror("复制预设失败", str(exc), parent=self.root)
            return "break"

        self.presets = updated
        self._refresh_presets(selected_id=clones[0].identifier)
        return "break"

    def _rename_selected(self):
        if not self._can_edit():
            return
        selected = self._selected_presets()
        if len(selected) != 1:
            messagebox.showinfo("修改名称", "请只选择一个预设。", parent=self.root)
            return
        preset = selected[0]
        name = simpledialog.askstring(
            "修改预设名称",
            "请输入新的预设名称：",
            initialvalue=preset.name,
            parent=self.root,
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            messagebox.showerror("修改失败", "预设名称不能为空。", parent=self.root)
            return
        previous_name = preset.name
        preset.name = name
        try:
            self.store.save(self.presets)
        except OSError as exc:
            preset.name = previous_name
            messagebox.showerror("修改失败", str(exc), parent=self.root)
            return
        self._refresh_presets(selected_id=preset.identifier)

    def _open_source_folder(self):
        selected = self._selected_presets()
        if len(selected) != 1:
            messagebox.showinfo("打开路径", "请只选择一个预设。", parent=self.root)
            return
        source = Path(selected[0].source)
        if not source.exists():
            messagebox.showerror("找不到源文件", str(source), parent=self.root)
            return
        folder = str(source.parent)
        try:
            if os.name == "nt":
                os.startfile(folder)
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError as exc:
            messagebox.showerror("无法打开文件夹", str(exc), parent=self.root)

    def _copy_to_clipboard(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    def _copy_preset_name(self):
        selected = self._selected_presets()
        if selected:
            self._copy_to_clipboard("\n".join(preset.name for preset in selected))

    def _copy_source_filename(self):
        selected = self._selected_presets()
        if selected:
            self._copy_to_clipboard(
                "\n".join(Path(preset.source).name for preset in selected)
            )

    def _copy_preset_filename(self):
        selected = self._selected_presets()
        if selected:
            self._copy_to_clipboard("\n".join(preset.filename for preset in selected))

    def _create_group(self):
        if not self._can_edit():
            return
        name = simpledialog.askstring(
            "新建预设组",
            "预设组名称：",
            parent=self.root,
        )
        if name is None:
            return
        name = name.strip()
        if not name or name == ALL_PRESETS_GROUP:
            messagebox.showerror("无法新建组", "请输入有效且未占用的组名称。", parent=self.root)
            return
        if any(group.name == name for group in self.store.groups):
            messagebox.showerror("无法新建组", "该预设组名称已存在。", parent=self.root)
            return

        group = PresetGroup(
            identifier=uuid.uuid4().hex,
            name=name,
            preset_ids=[],
        )
        self.store.groups.append(group)
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.groups.remove(group)
            messagebox.showerror("无法保存预设组", str(exc), parent=self.root)
            return
        self.group_var.set(name)
        self._refresh_presets()
        self._remember_selected_group()

    def _add_selection_to_group(self):
        if not self._can_edit():
            return
        selected = self._selected_presets()
        if not selected:
            messagebox.showinfo("加入预设组", "请先选择要加入组的预设。", parent=self.root)
            return
        if not self.store.groups:
            messagebox.showinfo("加入预设组", "请先新建一个预设组。", parent=self.root)
            return

        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("选择预设组")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        ttk.Label(dialog, text="将选中的预设加入：", padding=(12, 12, 12, 4)).pack()
        group_var = tk.StringVar(value=self.store.groups[0].name)
        combo = ttk.Combobox(
            dialog,
            textvariable=group_var,
            values=[group.name for group in self.store.groups],
            state="readonly",
            width=30,
        )
        combo.pack(padx=12, pady=4)

        def add_to_selected_group():
            group = next(
                (item for item in self.store.groups if item.name == group_var.get()),
                None,
            )
            if group is None:
                dialog.destroy()
                return
            previous = list(group.preset_ids)
            group.preset_ids = list(dict.fromkeys(
                group.preset_ids + [preset.identifier for preset in selected]
            ))
            try:
                self.store.save(self.presets)
            except OSError as exc:
                group.preset_ids = previous
                messagebox.showerror("无法保存预设组", str(exc), parent=dialog)
                return
            self.group_var.set(group.name)
            self._refresh_presets(selected_id=selected[0].identifier)
            self._remember_selected_group()
            dialog.destroy()

        buttons = ttk.Frame(dialog, padding=12)
        buttons.pack(fill=tk.X)
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="加入", command=add_to_selected_group).pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        center_window(dialog)
        dialog.deiconify()
        dialog.lift()
        dialog.grab_set()

    def _remove_selected_from_group(self):
        if not self._can_edit():
            return
        group = self._selected_group()
        selected_ids = {preset.identifier for preset in self._selected_presets()}
        if group is None or not selected_ids:
            return

        previous_ids = list(group.preset_ids)
        group.preset_ids = [
            preset_id for preset_id in group.preset_ids
            if preset_id not in selected_ids
        ]
        removed_count = len(previous_ids) - len(group.preset_ids)
        if not removed_count:
            return
        try:
            self.store.save(self.presets)
        except OSError as exc:
            group.preset_ids = previous_ids
            messagebox.showerror("移出预设组失败", str(exc), parent=self.root)
            return

        self._refresh_presets()
        self.status_var.set(
            f"已将 {removed_count} 个预设移出“{group.name}”；它们仍保留在全部预设中。"
        )

    def _delete_group(self):
        if not self._can_edit():
            return
        group = self._selected_group()
        if group is None:
            return
        group_preset_ids = set(group.preset_ids)
        group_presets = [
            preset for preset in self.presets
            if preset.identifier in group_preset_ids
        ]

        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("删除预设组")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            body,
            text=f"删除预设组“{group.name}”？\n组内包含 {len(group_presets)} 个预设。",
            justify=tk.LEFT,
        ).pack(anchor="w", pady=(0, 10))
        delete_presets_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            body,
            text="同时删除组内预设（也会从其他组中移除）",
            variable=delete_presets_var,
        ).pack(anchor="w")

        def delete_group():
            delete_ids = group_preset_ids if delete_presets_var.get() else set()
            updated = [
                preset for preset in self.presets
                if preset.identifier not in delete_ids
            ]
            original_groups = list(self.store.groups)
            original_group_ids = {
                item.identifier: list(item.preset_ids)
                for item in self.store.groups
            }
            self.store.groups = [
                item for item in self.store.groups
                if item.identifier != group.identifier
            ]
            if delete_ids:
                for item in self.store.groups:
                    item.preset_ids = [
                        preset_id for preset_id in item.preset_ids
                        if preset_id not in delete_ids
                    ]
            try:
                self.store.save(updated)
            except OSError as exc:
                self.store.groups = original_groups
                for item in self.store.groups:
                    item.preset_ids = original_group_ids[item.identifier]
                messagebox.showerror("删除失败", str(exc), parent=dialog)
                return

            self.presets = updated
            cleanup_errors = []
            for preset in group_presets if delete_ids else []:
                try:
                    self.store.remove_image(preset)
                except OSError as exc:
                    cleanup_errors.append(f"{preset.name}: {exc}")
            self.group_var.set(ALL_PRESETS_GROUP)
            self._refresh_presets()
            self._remember_selected_group()
            dialog.destroy()
            if cleanup_errors:
                messagebox.showwarning(
                    "预设组已删除",
                    "部分预设图片文件未能清理：\n" + "\n".join(cleanup_errors),
                    parent=self.root,
                )

        buttons = ttk.Frame(body)
        buttons.pack(fill=tk.X, pady=(16, 0))
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="删除组", command=delete_group).pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        center_window(dialog)
        dialog.deiconify()
        dialog.lift()
        dialog.grab_set()

    def _open_settings(self):
        if not self._can_edit():
            return
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("图片轮换设置")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        action_var = tk.StringVar(value=self.store.settings.get("close_action", "tray"))

        body = ttk.Frame(dialog, padding=16)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text="点击主窗口右上角 X 时：").pack(anchor="w", pady=(0, 8))
        ttk.Radiobutton(
            body,
            text="最小化到系统托盘（默认）",
            value="tray",
            variable=action_var,
        ).pack(anchor="w", pady=3)
        ttk.Radiobutton(
            body,
            text="最小化到任务栏",
            value="taskbar",
            variable=action_var,
        ).pack(anchor="w", pady=3)
        ttk.Radiobutton(
            body,
            text="直接退出程序",
            value="exit",
            variable=action_var,
        ).pack(anchor="w", pady=3)

        def open_log_folder():
            log_directory = get_log_directory()
            if log_directory is None:
                messagebox.showinfo(
                    "日志文件夹",
                    "当前无法创建日志文件夹，请查看程序控制台或启动错误提示。",
                    parent=dialog,
                )
                return
            try:
                if os.name == "nt":
                    os.startfile(str(log_directory))
                elif platform.system() == "Darwin":
                    subprocess.Popen(["open", str(log_directory)])
                else:
                    subprocess.Popen(["xdg-open", str(log_directory)])
            except OSError as exc:
                messagebox.showerror("无法打开日志文件夹", str(exc), parent=dialog)

        ttk.Button(
            body,
            text="打开日志文件夹",
            command=open_log_folder,
        ).pack(anchor="w", pady=(12, 0))

        def save_settings():
            old_settings = dict(self.store.settings)
            self.store.settings["close_action"] = action_var.get()
            try:
                self.store.save(self.presets)
            except OSError as exc:
                self.store.settings = old_settings
                messagebox.showerror("无法保存设置", str(exc), parent=dialog)
                return
            dialog.destroy()

        buttons = ttk.Frame(body)
        buttons.pack(fill=tk.X, pady=(16, 0))
        ttk.Button(buttons, text="取消", command=dialog.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="保存", command=save_settings).pack(
            side=tk.RIGHT, padx=(0, 8)
        )
        center_window(dialog)
        dialog.deiconify()
        dialog.lift()
        dialog.grab_set()

    def _ensure_tray_icon(self):
        if self.tray.ensure_icon():
            return True
        self.status_var.set(
            f"托盘不可用，将最小化到任务栏：{self.tray.last_error}"
        )
        return False

    def _restore_window(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def _stop_tray_icon(self):
        self.tray.stop()

    def _import_image(self):
        if not self._can_edit():
            return
        initial_directory = Path(self.last_import_directory or Path.home())
        if not initial_directory.is_dir():
            initial_directory = Path.home()
        path = filedialog.askopenfilename(
            title="选择要编辑的图片",
            initialdir=str(initial_directory),
            filetypes=[
                ("图片文件", "*.bmp *.gif *.jpeg *.jpg *.png *.webp"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return

        source_path = Path(path)
        self.last_import_directory = str(source_path.parent)
        self.store.last_import_directory = self.last_import_directory
        try:
            self.store.save(self.presets)
        except OSError as exc:
            messagebox.showwarning(
                "无法保存上次目录",
                f"图片仍可继续导入，但下次启动时可能无法记住该目录：{exc}",
                parent=self.root,
            )

        try:
            ImagePresetEditor(
                self.root,
                source_path,
                self._save_preset,
                orientation=self.store.settings.get("editor_orientation", "portrait"),
                rotation=self.store.settings.get("editor_rotation", 0),
                on_editor_settings=self._save_editor_settings,
            )
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法打开图片", str(exc), parent=self.root)

    def _save_editor_settings(self, orientation: str, rotation: int):
        previous = dict(self.store.settings)
        self.store.settings["editor_orientation"] = orientation
        self.store.settings["editor_rotation"] = rotation
        try:
            self.store.save(self.presets)
        except OSError:
            self.store.settings = previous
            raise

    def _save_preset(
        self,
        name: str,
        source: Path,
        image: Image.Image,
        orientation: str,
    ):
        if not self._can_edit():
            return
        self.presets = self.store.add(
            self.presets,
            name,
            source,
            image,
            orientation,
            group=self._selected_group(),
        )
        preset = self.presets[-1]
        self._refresh_presets(selected_id=preset.identifier)
        self.status_var.set(f"已保存预设“{preset.name}”。轮换时将使用裁切后的预览结果。")

    def _delete_selected(self):
        if not self._can_edit():
            return
        selected = self._selected_presets()
        if not selected:
            return
        if not messagebox.askyesno(
            "删除预设",
            f"确定删除选中的 {len(selected)} 个预设吗？",
            parent=self.root,
        ):
            return

        selected_ids = {preset.identifier for preset in selected}
        updated = [
            preset for preset in self.presets if preset.identifier not in selected_ids
        ]
        previous_group_ids = {
            group.identifier: list(group.preset_ids) for group in self.store.groups
        }
        for group in self.store.groups:
            group.preset_ids = [
                preset_id
                for preset_id in group.preset_ids
                if preset_id not in selected_ids
            ]
        try:
            self.store.save(updated)
        except OSError as exc:
            for group in self.store.groups:
                group.preset_ids = previous_group_ids[group.identifier]
            messagebox.showerror("删除失败", str(exc), parent=self.root)
            return

        self.presets = updated
        cleanup_errors = []
        for preset in selected:
            try:
                self.store.remove_image(preset)
            except OSError as exc:
                cleanup_errors.append(f"{preset.name}: {exc}")
        self._refresh_presets()
        if cleanup_errors:
            messagebox.showwarning(
                "预设已删除",
                "部分预设图片文件未能清理：\n" + "\n".join(cleanup_errors),
                parent=self.root,
            )

    def _start(self):
        if self.worker is not None:
            return
        try:
            interval = int(self.interval_var.get())
            if not INTERVAL_RANGE[0] <= interval <= INTERVAL_RANGE[1]:
                raise ValueError(
                    f"切换间隔必须在 {INTERVAL_RANGE[0]} 到 {INTERVAL_RANGE[1]} 秒之间。"
                )
            group = self._selected_group()
            presets_by_id = {
                preset.identifier: preset for preset in self.presets
            }
            if group:
                rotation_presets = [
                    presets_by_id[preset_id]
                    for preset_id in dict.fromkeys(group.preset_ids)
                    if preset_id in presets_by_id
                ]
            else:
                rotation_presets = list(self.presets)
            if not rotation_presets:
                raise ValueError("请先导入图片并保存至少一个预设。")
        except ValueError as exc:
            messagebox.showerror("无法开始轮换", str(exc), parent=self.root)
            return

        changed = self._revalidate_presets(rotation_presets)
        if changed:
            selected = self.preset_tree.selection()
            self._refresh_presets(selected_id=selected[0] if selected else None)

        valid_presets = [
            preset for preset in rotation_presets if not preset.broken_reason
        ]
        if not valid_presets:
            messagebox.showerror(
                "无法开始轮换",
                "选中的预设均已损坏，无法开始轮换。",
                parent=self.root,
            )
            return

        self._save_interval_setting()
        self.stop_event.clear()
        self.pending_error = None
        self.exit_when_stopped = False
        self.current_brightness = int(self.brightness_var.get())
        self._set_running(True)
        skipped = len(rotation_presets) - len(valid_presets)
        if skipped:
            self.status_var.set(
                f"正在连接屏幕…（已跳过 {skipped} 个损坏预设）"
            )
        else:
            self.status_var.set("正在连接屏幕…")
        self.worker = RotationWorker(
            presets=valid_presets,
            interval=interval,
            com_port=self.port_var.get(),
            store=self.store,
            events=self.events,
            stop_event=self.stop_event,
            initial_brightness=self.current_brightness,
        )
        self.worker.start()

    def _poll_events(self):
        self.poll_after_id = None
        if self._destroyed:
            return
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break

            if isinstance(event, Connected):
                self.status_var.set(f"已连接屏幕：{event.port}")
            elif isinstance(event, BrightnessApplied):
                self.status_var.set(f"屏幕亮度已调整为 {event.level}%。")
            elif isinstance(event, FrameDisplayed):
                self._set_main_preview(event.frame)
                self.current_var.set(
                    f"正在显示：{event.preset.name}"
                    f"（{event.index + 1}/{event.total}）"
                )
                self.status_var.set(f"正在轮换预设：{event.preset.name}")
            elif isinstance(event, PresetDamaged):
                self._set_preset_damaged(event.preset, event.reason)
                self.status_var.set(
                    f"预设“{event.preset.name}”已损坏，已自动跳过：{event.reason}"
                )
                if event.preset.identifier in self.preset_tree.selection():
                    self.current_var.set(event.preset.name[:24])
                    self._set_main_preview(
                        None,
                        f"预设已损坏\n{event.reason}",
                    )
                    self.preview_image = None
            elif isinstance(event, RotationError):
                self.pending_error = event.message
                self.status_var.set("轮换已停止，发生错误。")
            elif isinstance(event, RotationStopped):
                self.worker = None
                self._set_running(False)
                if self.exit_when_stopped:
                    self._destroyed = True
                    self._stop_tray_icon()
                    self.root.destroy()
                    return
                if self.pending_error:
                    messagebox.showerror(
                        "图片轮换错误",
                        self.pending_error,
                        parent=self.root,
                    )
                    self.pending_error = None
                elif self.stop_event.is_set():
                    self.status_var.set("已停止，屏幕保留最后显示的图片。")
                else:
                    self.status_var.set("轮换已停止。")
            elif isinstance(event, RestoreWindow):
                self._restore_window()
            elif isinstance(event, ExitRequested):
                self._exit_app()
                if self._destroyed:
                    return

        if self._destroyed:
            return
        self.poll_after_id = self.root.after(100, self._poll_events)

    def _set_running(self, running: bool):
        state = tk.DISABLED if running else tk.NORMAL
        self.import_button.configure(state=state)
        can_delete = not running and bool(self.preset_tree.selection())
        self.delete_button.configure(state=tk.NORMAL if can_delete else tk.DISABLED)
        self.interval_entry.configure(state=state)
        self.port_combo.configure(state=tk.DISABLED if running else "readonly")
        self.refresh_button.configure(state=state)
        self.settings_button.configure(state=state)
        self.group_combo.configure(state=tk.DISABLED if running else "readonly")
        if running:
            self.preset_tree.state(["disabled"])
        else:
            self.preset_tree.state(["!disabled"])
        self.create_group_button.configure(state=state)
        self.add_group_button.configure(state=state)
        self.delete_group_button.configure(
            state=tk.DISABLED if running or self._selected_group() is None else tk.NORMAL
        )
        self.start_button.configure(
            state=tk.DISABLED
            if running or not self.preset_tree.get_children()
            else tk.NORMAL
        )
        self.stop_button.configure(state=tk.NORMAL if running else tk.DISABLED)

    def _stop(self):
        if self.worker is not None:
            self.stop_event.set()
            self.stop_button.configure(state=tk.DISABLED)
            self.status_var.set("正在停止并关闭屏幕连接…")

    def _save_window_state(self):
        if self._destroyed:
            return
        previous_settings = dict(self.store.settings)
        self._sync_controls_to_settings()
        self._remember_sash_ratio()
        geometry = self._last_window_geometry
        if geometry is None:
            try:
                if self.root.state() == "normal":
                    geometry = {
                        "x": self.root.winfo_x(),
                        "y": self.root.winfo_y(),
                        "width": self.root.winfo_width(),
                        "height": self.root.winfo_height(),
                    }
            except tk.TclError:
                geometry = None

        if geometry is not None:
            self.store.settings["window_geometry"] = geometry
            self._last_window_geometry = geometry
        self.store.settings["sash_ratio"] = float(self._last_sash_ratio)
        try:
            self.store.save(self.presets)
        except OSError as exc:
            self.store.settings = previous_settings
            logger.warning("Cannot save window state: %s", exc)
            if not self._destroyed:
                self.status_var.set(f"无法保存窗口位置或布局：{exc}")

    def _sync_controls_to_settings(self):
        self.store.settings["brightness"] = int(self.brightness_var.get())
        try:
            interval = int(self.interval_var.get())
        except (TypeError, ValueError):
            interval = None
        if interval is not None and INTERVAL_RANGE[0] <= interval <= INTERVAL_RANGE[1]:
            self.store.settings["interval"] = interval
        self.store.settings["port"] = self.port_var.get()
        group = self._selected_group()
        self.store.settings["selected_group"] = (
            group.identifier if group is not None else None
        )

    def _exit_app(self):
        if self._destroyed:
            return
        if self.worker is not None:
            self._save_window_state()
            self.exit_when_stopped = True
            self.stop_event.set()
            self._set_running(True)
            self.status_var.set("正在停止轮换并退出程序…")
            return
        self._save_window_state()
        self._destroyed = True
        self._stop_tray_icon()
        if self.poll_after_id is not None:
            self.root.after_cancel(self.poll_after_id)
            self.poll_after_id = None
        self.root.destroy()

    def _on_close(self):
        self._save_window_state()
        close_action = self.store.settings.get("close_action", "tray")
        if close_action == "exit":
            self._exit_app()
        elif close_action == "taskbar":
            self.root.iconify()
            self.status_var.set("窗口已最小化到任务栏，程序仍在后台运行。")
        elif self._ensure_tray_icon():
            self.root.withdraw()
            self.status_var.set("程序正在系统托盘运行。")
        else:
            self.root.iconify()
