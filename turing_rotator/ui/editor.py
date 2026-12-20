# SPDX-License-Identifier: GPL-3.0-or-later
"""Crop and rotation editor dialog for imported images."""

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from ..constants import PREVIEW_BOX_SIZE
from ..imaging import (
    centered_crop_box,
    display_size,
    load_rgb_image,
    render_crop,
)
from .widgets import center_window


class ImagePresetEditor:
    def __init__(
        self,
        parent,
        source_path: Path,
        on_save,
        orientation: str = "portrait",
        rotation: int = 0,
        on_editor_settings=None,
    ):
        self.source_path = source_path
        self.on_save = on_save
        self.source_image = load_rgb_image(source_path)
        self.rotation = rotation
        self.image = self._rotated_image()
        self.on_editor_settings = on_editor_settings
        self.orientation_var = tk.StringVar(value=orientation)
        self.crop_box = centered_crop_box(
            self.image.size,
            self.orientation_var.get(),
        )
        self.drag_start = None
        self.drag_origin = None
        self.drag_mode = None
        self.resize_anchor = None
        self.resize_direction = None
        self.display_bounds = (0, 0, 0, 0)
        self.display_scale = (1.0, 1.0)
        self.source_photo = None
        self.result_photo = None

        self.window = tk.Toplevel(parent)
        self.window.withdraw()
        self.window.title(f"编辑图片预设 - {source_path.name}")
        self.window.geometry("820x700")
        self.window.minsize(760, 660)
        self.window.transient(parent)

        self.name_var = tk.StringVar(value=source_path.stem)
        self._build_ui()
        self._refresh_previews()
        center_window(self.window)
        self.window.deiconify()
        self.window.lift()
        self.window.grab_set()

    def _build_ui(self):
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        frame.columnconfigure(1, weight=1)

        toolbar = ttk.Frame(frame)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ttk.Button(toolbar, text="向左旋转 90°", command=self._rotate_left).pack(
            side=tk.LEFT
        )
        ttk.Button(toolbar, text="向右旋转 90°", command=self._rotate_right).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        ttk.Button(toolbar, text="重置居中裁切", command=self._reset_crop).pack(
            side=tk.LEFT, padx=(8, 0)
        )

        direction_frame = ttk.Frame(frame)
        direction_frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 6))
        ttk.Label(direction_frame, text="显示方向：").pack(side=tk.LEFT)
        ttk.Radiobutton(
            direction_frame,
            text="竖向显示",
            value="portrait",
            variable=self.orientation_var,
            command=self._orientation_changed,
        ).pack(side=tk.LEFT, padx=(4, 10))
        ttk.Radiobutton(
            direction_frame,
            text="横向显示",
            value="landscape",
            variable=self.orientation_var,
            command=self._orientation_changed,
        ).pack(side=tk.LEFT)
        ttk.Label(
            frame,
            text="框内拖动可移动，拖动角点可调整大小，框外拖动可重新选择；裁切比例随显示方向固定。",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 8))

        self.source_canvas = tk.Canvas(
            frame,
            width=320,
            height=480,
            background="#202020",
            highlightthickness=1,
            highlightbackground="#777777",
        )
        self.source_canvas.grid(row=3, column=0, sticky="n", padx=(0, 16))
        self.source_canvas.bind("<ButtonPress-1>", self._begin_crop)
        self.source_canvas.bind("<B1-Motion>", self._drag_crop)
        self.source_canvas.bind("<ButtonRelease-1>", self._end_crop)
        self.source_canvas.bind("<Motion>", self._update_cursor)

        preview_frame = ttk.LabelFrame(frame, text="屏幕预览", padding=8)
        preview_frame.grid(row=3, column=1, sticky="nw")
        self.result_canvas = tk.Canvas(
            preview_frame,
            width=PREVIEW_BOX_SIZE[0],
            height=PREVIEW_BOX_SIZE[1],
            background="#202020",
            highlightthickness=0,
        )
        self.result_canvas.pack()
        ttk.Label(
            preview_frame,
            text="保存后以此效果加入轮播。",
            wraplength=200,
            justify=tk.CENTER,
        ).pack(pady=(8, 0))

        footer = ttk.Frame(frame)
        footer.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Label(footer, text="预设名称：").pack(side=tk.LEFT)
        name_entry = ttk.Entry(footer, textvariable=self.name_var, width=30)
        name_entry.pack(side=tk.LEFT, padx=(6, 14))
        ttk.Button(footer, text="取消", command=self.window.destroy).pack(
            side=tk.RIGHT
        )
        ttk.Button(footer, text="保存预设", command=self._save).pack(
            side=tk.RIGHT, padx=(0, 8)
        )

    def _refresh_previews(self):
        canvas_width = int(self.source_canvas["width"])
        canvas_height = int(self.source_canvas["height"])
        scale = min(
            canvas_width / self.image.width,
            canvas_height / self.image.height,
        )
        display_width = max(1, round(self.image.width * scale))
        display_height = max(1, round(self.image.height * scale))
        offset_x = (canvas_width - display_width) / 2
        offset_y = (canvas_height - display_height) / 2
        self.display_bounds = (
            offset_x,
            offset_y,
            offset_x + display_width,
            offset_y + display_height,
        )
        self.display_scale = (
            display_width / self.image.width,
            display_height / self.image.height,
        )

        display = self.image.resize(
            (display_width, display_height),
            Image.Resampling.LANCZOS,
        )
        self.source_photo = ImageTk.PhotoImage(display)
        self.source_canvas.delete("all")
        self.source_canvas.create_image(
            offset_x,
            offset_y,
            anchor=tk.NW,
            image=self.source_photo,
        )
        self._draw_crop_box()

        result = render_crop(
            self.image,
            self.crop_box,
            self.orientation_var.get(),
        )
        result.thumbnail(PREVIEW_BOX_SIZE, Image.Resampling.LANCZOS)
        self.result_photo = ImageTk.PhotoImage(result)
        self.result_canvas.delete("all")
        self.result_canvas.create_image(
            PREVIEW_BOX_SIZE[0] // 2,
            PREVIEW_BOX_SIZE[1] // 2,
            image=self.result_photo,
            anchor=tk.CENTER,
        )

    def _draw_crop_box(self):
        left, top, right, bottom = self.crop_box
        scale_x, scale_y = self.display_scale
        offset_x, offset_y, _, _ = self.display_bounds
        self.source_canvas.create_rectangle(
            offset_x + left * scale_x,
            offset_y + top * scale_y,
            offset_x + right * scale_x,
            offset_y + bottom * scale_y,
            outline="#36d17c",
            width=2,
        )
        handle_radius = 5
        for x, y in ((left, top), (right, top), (left, bottom), (right, bottom)):
            canvas_x = offset_x + x * scale_x
            canvas_y = offset_y + y * scale_y
            self.source_canvas.create_rectangle(
                canvas_x - handle_radius,
                canvas_y - handle_radius,
                canvas_x + handle_radius,
                canvas_y + handle_radius,
                fill="#36d17c",
                outline="#202020",
            )

    def _canvas_point(self, x, y, clamp=False):
        left, top, right, bottom = self.display_bounds
        if not clamp and not (left <= x <= right and top <= y <= bottom):
            return None
        scale_x, scale_y = self.display_scale
        image_x = round((x - left) / scale_x)
        image_y = round((y - top) / scale_y)
        return (
            min(max(image_x, 0), self.image.width),
            min(max(image_y, 0), self.image.height),
        )

    def _begin_crop(self, event):
        point = self._canvas_point(event.x, event.y)
        if point is None:
            return

        handle = self._resize_handle(point)
        left, top, right, bottom = self.crop_box
        if handle is not None:
            self.drag_mode = "resize"
            self.drag_start = point
            self.drag_origin = self.crop_box
            self.resize_anchor, self.resize_direction = handle
        elif left <= point[0] <= right and top <= point[1] <= bottom:
            self.drag_mode = "move"
            self.drag_start = point
            self.drag_origin = self.crop_box
        else:
            self.drag_mode = "draw"
            self.drag_start = point

    def _drag_crop(self, event):
        if self.drag_start is None:
            return
        point = self._canvas_point(event.x, event.y, clamp=True)
        if self.drag_mode == "move":
            left, top, right, bottom = self.drag_origin
            width = right - left
            height = bottom - top
            new_left = min(
                max(left + point[0] - self.drag_start[0], 0),
                self.image.width - width,
            )
            new_top = min(
                max(top + point[1] - self.drag_start[1], 0),
                self.image.height - height,
            )
            box = (new_left, new_top, new_left + width, new_top + height)
        elif self.drag_mode == "resize":
            box = self._crop_from_anchor(
                self.resize_anchor,
                point,
                self.resize_direction,
            )
        else:
            box = self._crop_from_drag(self.drag_start, point)
        if box is not None:
            self.crop_box = box
            self._refresh_previews()

    def _end_crop(self, event):
        if self.drag_start is not None:
            self._drag_crop(event)
        self.drag_start = None
        self.drag_origin = None
        self.drag_mode = None
        self.resize_anchor = None
        self.resize_direction = None

    def _crop_from_drag(self, start, end):
        start_x, start_y = start
        end_x, end_y = end
        direction = (
            1 if end_x >= start_x else -1,
            1 if end_y >= start_y else -1,
        )
        return self._crop_from_anchor(start, end, direction)

    def _crop_from_anchor(self, anchor, point, direction):
        anchor_x, anchor_y = anchor
        point_x, point_y = point
        direction_x, direction_y = direction
        max_width = self.image.width - anchor_x if direction_x > 0 else anchor_x
        max_height = self.image.height - anchor_y if direction_y > 0 else anchor_y
        target_width, target_height = display_size(self.orientation_var.get())
        aspect = target_width / target_height

        width = min(
            max(0, (point_x - anchor_x) * direction_x),
            max(0, (point_y - anchor_y) * direction_y) * aspect,
            max_width,
            max_height * aspect,
        )
        height = width / aspect
        if width < 2 or height < 3:
            return None

        x2 = anchor_x + direction_x * width
        y2 = anchor_y + direction_y * height
        left = round(min(anchor_x, x2))
        top = round(min(anchor_y, y2))
        right = min(self.image.width, max(left + 1, round(max(anchor_x, x2))))
        bottom = min(self.image.height, max(top + 1, round(max(anchor_y, y2))))
        return left, top, right, bottom

    def _resize_handle(self, point):
        left, top, right, bottom = self.crop_box
        scale_x, scale_y = self.display_scale
        tolerance_x = 10 / scale_x
        tolerance_y = 10 / scale_y
        handles = (
            ((left, top), (right, bottom), (-1, -1)),
            ((right, top), (left, bottom), (1, -1)),
            ((left, bottom), (right, top), (-1, 1)),
            ((right, bottom), (left, top), (1, 1)),
        )
        for corner, anchor, direction in handles:
            if (
                abs(point[0] - corner[0]) <= tolerance_x
                and abs(point[1] - corner[1]) <= tolerance_y
            ):
                return anchor, direction
        return None

    def _update_cursor(self, event):
        point = self._canvas_point(event.x, event.y)
        if point is None:
            cursor = "crosshair"
        elif self._resize_handle(point) is not None:
            cursor = "sizing"
        else:
            left, top, right, bottom = self.crop_box
            cursor = (
                "fleur"
                if left <= point[0] <= right and top <= point[1] <= bottom
                else "crosshair"
            )
        self.source_canvas.configure(cursor=cursor)

    def _rotate_left(self):
        self.rotation = (self.rotation - 90) % 360
        self.image = self._rotated_image()
        self.crop_box = centered_crop_box(self.image.size, self.orientation_var.get())
        self._refresh_previews()
        self._save_editor_settings()

    def _rotate_right(self):
        self.rotation = (self.rotation + 90) % 360
        self.image = self._rotated_image()
        self.crop_box = centered_crop_box(self.image.size, self.orientation_var.get())
        self._refresh_previews()
        self._save_editor_settings()

    def _reset_crop(self):
        self.crop_box = centered_crop_box(self.image.size, self.orientation_var.get())
        self._refresh_previews()

    def _orientation_changed(self):
        self.crop_box = centered_crop_box(self.image.size, self.orientation_var.get())
        self._refresh_previews()
        self._save_editor_settings()

    def _rotated_image(self):
        rotation_methods = {
            90: Image.Transpose.ROTATE_270,
            180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_90,
        }
        method = rotation_methods.get(self.rotation)
        return (
            self.source_image.transpose(method)
            if method is not None
            else self.source_image.copy()
        )

    def _save_editor_settings(self):
        if self.on_editor_settings is None:
            return
        try:
            self.on_editor_settings(self.orientation_var.get(), self.rotation)
        except OSError as exc:
            messagebox.showerror(
                "无法保存编辑偏好",
                f"本次编辑仍可继续，但下次导入时可能无法沿用这些设置：{exc}",
                parent=self.window,
            )

    def _save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("无法保存", "请填写预设名称。", parent=self.window)
            return

        try:
            orientation = self.orientation_var.get()
            result = render_crop(self.image, self.crop_box, orientation)
            self.on_save(name, self.source_path, result, orientation)
        except Exception as exc:
            messagebox.showerror("保存预设失败", str(exc), parent=self.window)
            return

        self.window.destroy()
