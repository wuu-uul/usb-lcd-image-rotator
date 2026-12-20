# SPDX-License-Identifier: GPL-3.0-or-later
"""GUI application entry point."""

import tkinter as tk
from tkinter import messagebox

from library.log import logger

from .ui.main_window import ImageRotator


def run() -> int:
    root = tk.Tk()

    def report_callback_exception(exc_type, exc_value, exc_tb):
        logger.error(
            "Unhandled Tk callback exception",
            exc_info=(exc_type, exc_value, exc_tb),
        )
        try:
            messagebox.showerror(
                "程序错误",
                f"界面操作发生错误：{exc_value}\n\n详细信息已写入日志。",
                parent=root,
            )
        except Exception:
            pass

    root.report_callback_exception = report_callback_exception
    try:
        ImageRotator(root)
    except (OSError, ValueError) as exc:
        logger.exception("Cannot load application data")
        messagebox.showerror("无法加载图片预设", str(exc), parent=root)
        try:
            root.destroy()
        except Exception:
            pass
        return 1
    except Exception as exc:
        logger.exception("Cannot start application")
        messagebox.showerror(
            "程序启动失败",
            f"程序启动失败：{exc}\n\n详细信息已写入日志。",
            parent=root,
        )
        try:
            root.destroy()
        except Exception:
            pass
        return 1
    root.mainloop()
    return 0
