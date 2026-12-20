# SPDX-License-Identifier: GPL-3.0-or-later
"""Startup checks and visible startup errors (including under pythonw)."""

import importlib
import logging
import sys
from typing import List, Tuple

from .logging_setup import setup_logging

REQUIRED_MODULES: Tuple[Tuple[str, str], ...] = (
    ("tkinter", "tkinter（Python 标准组件）"),
    ("PIL", "Pillow"),
    ("numpy", "numpy"),
    ("serial", "pyserial"),
    ("pystray", "pystray"),
)


def find_missing_dependencies() -> List[Tuple[str, str]]:
    missing: List[Tuple[str, str]] = []
    for module_name, package_name in REQUIRED_MODULES:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            missing.append((package_name, str(exc)))
    return missing


def show_error(title: str, message: str):
    """Show a native dialog without depending on Tkinter or a console."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
    except Exception:
        stream = sys.stderr
        if stream is not None:
            print(f"{title}\n{message}", file=stream)


def missing_dependency_message(missing: List[Tuple[str, str]]) -> str:
    details = "\n".join(
        f"- {package_name}：{error}" for package_name, error in missing
    )
    return (
        "程序缺少以下运行依赖，无法启动：\n\n"
        f"{details}\n\n"
        "请退出程序后，在本程序所在目录的 PowerShell 中执行：\n"
        ".\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt --no-cache-dir\n\n"
        "然后重新启动。安装说明见 README.md。"
    )


def main() -> int:
    log_file = setup_logging()
    logger = logging.getLogger("turing")

    missing = find_missing_dependencies()
    if missing:
        logger.error("Missing startup dependencies: %s", missing)
        show_error(
            "图灵智显图片轮换 - 缺少依赖",
            missing_dependency_message(missing),
        )
        return 1

    try:
        from .app import run

        return run()
    except Exception as exc:
        logger.exception("Application failed to start")
        log_hint = f"\n\n日志文件：{log_file}" if log_file is not None else ""
        show_error(
            "图灵智显图片轮换 - 启动失败",
            f"程序启动失败：{exc}{log_hint}",
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
