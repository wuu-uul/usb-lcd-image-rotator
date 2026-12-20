# SPDX-License-Identifier: GPL-3.0-or-later
"""Configure logging in the user's data directory before importing device code."""

import logging
import sys
import tempfile
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from .constants import LOG_DIRECTORY_NAME, PRESET_DIRECTORY

_active_log_directory: Optional[Path] = None


def get_log_directory() -> Optional[Path]:
    return _active_log_directory


def _create_directory(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return directory.is_dir()


def setup_logging(log_directory: Optional[Path] = None) -> Optional[Path]:
    """Install file (and, when available, console) logging handlers.

    Returns the log file path, or None if neither the preferred directory nor
    the temporary fallback can be used. Logging failure never prevents startup.
    """
    global _active_log_directory

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except OSError:
            pass
    root.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    _active_log_directory = None
    log_file: Optional[Path] = None
    preferred = log_directory or (PRESET_DIRECTORY / LOG_DIRECTORY_NAME)
    candidates = [
        preferred,
        Path(tempfile.gettempdir()) / "turing-smart-screen-image-rotator" / "logs",
    ]
    for directory in candidates:
        if not _create_directory(directory):
            continue
        candidate_file = directory / "app.log"
        try:
            file_handler = RotatingFileHandler(
                candidate_file,
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
        except OSError:
            continue
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
        _active_log_directory = directory
        log_file = candidate_file
        break

    if sys.stderr is not None:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

    logger = logging.getLogger("turing")
    logger.setLevel(logging.DEBUG)
    return log_file
