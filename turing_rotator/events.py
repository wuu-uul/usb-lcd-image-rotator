# SPDX-License-Identifier: GPL-3.0-or-later
"""Events passed from worker/tray threads to the Tk main thread."""

from dataclasses import dataclass

from PIL import Image

from .models import ImagePreset


@dataclass(frozen=True)
class Connected:
    port: str


@dataclass(frozen=True)
class BrightnessApplied:
    level: int


@dataclass(frozen=True)
class FrameDisplayed:
    preset: ImagePreset
    index: int
    total: int
    frame: Image.Image


@dataclass(frozen=True)
class PresetDamaged:
    preset: ImagePreset
    reason: str


@dataclass(frozen=True)
class RotationError:
    message: str


@dataclass(frozen=True)
class RotationStopped:
    pass


@dataclass(frozen=True)
class RestoreWindow:
    pass


@dataclass(frozen=True)
class ExitRequested:
    pass
