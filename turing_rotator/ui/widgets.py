# SPDX-License-Identifier: GPL-3.0-or-later
"""Small Tkinter helpers shared by the main window and editor."""

import tkinter as tk
from tkinter import ttk
from typing import Tuple


def center_window(window: tk.Misc):
    window.update_idletasks()
    geometry = window.winfo_geometry().split("+", 1)[0].split("x")
    min_width, min_height = window.minsize()
    width = max(window.winfo_reqwidth(), int(geometry[0]), min_width)
    height = max(window.winfo_reqheight(), int(geometry[1]), min_height)
    x = max(0, (window.winfo_screenwidth() - width) // 2)
    y = max(0, (window.winfo_screenheight() - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}")


def clamp_window_geometry(
    width: int,
    height: int,
    x: int,
    y: int,
    min_width: int,
    min_height: int,
    screen_x: int,
    screen_y: int,
    screen_width: int,
    screen_height: int,
) -> Tuple[int, int, int, int]:
    """Clamp a saved window rectangle to the virtual screen."""
    width = max(min_width, min(width, screen_width))
    height = max(min_height, min(height, screen_height))
    if width > screen_width:
        width = screen_width
    if height > screen_height:
        height = screen_height
    max_x = screen_x + screen_width - width
    max_y = screen_y + screen_height - height
    x = max(screen_x, min(x, max_x))
    y = max(screen_y, min(y, max_y))
    return width, height, x, y


class HoverTooltip:
    def __init__(self, widget: tk.Widget, text: str):
        self.widget = widget
        self.text = text
        self.window = None
        self.after_id = None
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self._hide)
        widget.bind("<ButtonPress-1>", self._hide)

    def _schedule(self, event=None):
        self._cancel()
        self.after_id = self.widget.after(450, self._show)

    def _show(self):
        self.after_id = None
        if self.window is not None or not self.widget.winfo_exists():
            return
        self.window = tk.Toplevel(self.widget)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        ttk.Label(
            self.window,
            text=self.text,
            justify=tk.LEFT,
            padding=(8, 6),
            wraplength=300,
        ).pack()
        x = self.widget.winfo_pointerx() + 14
        y = self.widget.winfo_pointery() + 18
        self.window.geometry(f"+{x}+{y}")

    def _cancel(self):
        if self.after_id is not None:
            self.widget.after_cancel(self.after_id)
            self.after_id = None

    def _hide(self, event=None):
        self._cancel()
        if self.window is not None:
            self.window.destroy()
            self.window = None
