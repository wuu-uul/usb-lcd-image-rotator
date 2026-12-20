# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared constants for the image preset rotator."""

from pathlib import Path

DISPLAY_SIZE = (320, 480)
LANDSCAPE_SIZE = (480, 320)
PREVIEW_BOX_SIZE = (200, 300)
SUPPORTED_EXTENSIONS = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".webp"}

PRESET_DIRECTORY = Path.home() / ".turing-smart-screen-image-rotator"
LOG_DIRECTORY_NAME = "logs"
ALL_PRESETS_GROUP = "全部预设"

DEFAULT_INTERVAL = 60
INTERVAL_RANGE = (5, 86400)
DEFAULT_BRIGHTNESS = 50
DEFAULT_WINDOW_SIZE = (980, 650)
MIN_WINDOW_SIZE = (760, 560)
DEFAULT_SASH_RATIO = 0.75
PORT_AUTO = "AUTO"
DEFAULT_FRAME_CACHE_BYTES = 64 * 1024 * 1024
