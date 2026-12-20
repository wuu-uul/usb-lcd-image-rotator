# SPDX-License-Identifier: GPL-3.0-or-later
"""Preset rotation worker. It never touches Tk; it only emits events."""

import queue
import threading
import time
from typing import List

from library.lcd.lcd_comm import Orientation
from library.log import logger

from .cache import FrameCache
from .device import SafeLcdCommRevA
from .events import (
    BrightnessApplied,
    Connected,
    FrameDisplayed,
    PresetDamaged,
    RotationError,
    RotationStopped,
)
from .imaging import PresetImageError, display_size
from .models import ImagePreset
from .store import PresetStore


class RotationState:
    """The active rotation list, including its current index and total count."""

    def __init__(self, presets: List[ImagePreset]):
        self.presets = list(presets)
        if not self.presets:
            raise ValueError("轮换列表不能为空。")
        self.index = 0

    @property
    def total(self) -> int:
        return len(self.presets)

    @property
    def current(self) -> ImagePreset:
        return self.presets[self.index]

    def advance(self):
        self.index = (self.index + 1) % len(self.presets)

    def drop_current(self) -> bool:
        """Remove the current preset; return whether any presets remain."""
        self.presets.pop(self.index)
        if not self.presets:
            self.index = 0
            return False
        if self.index >= len(self.presets):
            self.index = 0
        return True


class RotationWorker(threading.Thread):
    def __init__(
        self,
        presets: List[ImagePreset],
        interval: int,
        com_port: str,
        store: PresetStore,
        events: "queue.Queue",
        stop_event: threading.Event,
        initial_brightness: int,
    ):
        super().__init__(name="ImageRotator")
        self._state = RotationState(presets)
        self._interval = interval
        self._com_port = com_port
        self._store = store
        self.events = events
        self.stop_event = stop_event
        self._initial_brightness = initial_brightness
        self._brightness_lock = threading.Lock()
        self._requested_brightness = None
        self._brightness_changed = threading.Event()

    def request_brightness(self, level: int):
        level = max(0, min(100, int(level)))
        with self._brightness_lock:
            self._requested_brightness = level
        self._brightness_changed.set()

    def _take_requested_brightness(self):
        with self._brightness_lock:
            level = self._requested_brightness
            self._requested_brightness = None
            self._brightness_changed.clear()
        return level

    def _apply_requested_brightness(self, lcd):
        level = self._take_requested_brightness()
        if level is None:
            return
        lcd.SetBrightness(level)
        self.events.put(BrightnessApplied(level))

    def run(self):
        lcd = None
        cache = None
        current_preset = None
        try:
            lcd = SafeLcdCommRevA(
                com_port=self._com_port,
                display_width=display_size("portrait")[0],
                display_height=display_size("portrait")[1],
            )
            lcd.InitializeComm()
            lcd.SetBrightness(self._initial_brightness)
            self.events.put(Connected(lcd.com_port))

            cache = FrameCache()
            next_frame_at = time.monotonic()
            while not self.stop_event.is_set():
                self._apply_requested_brightness(lcd)

                preset = self._state.current
                try:
                    frame = cache.get_or_load(
                        preset,
                        self._store.image_path(preset),
                    )
                except (PresetImageError, ValueError) as exc:
                    self.events.put(PresetDamaged(preset, str(exc)))
                    logger.warning(
                        "Preset is unusable and will be skipped: %s (%s)",
                        preset.name,
                        exc,
                    )
                    if not self._state.drop_current():
                        current_preset = None
                        raise RuntimeError("没有可用的预设，轮换已停止。") from exc
                    continue

                if self.stop_event.is_set():
                    break

                current_preset = preset
                orientation = (
                    Orientation.LANDSCAPE
                    if preset.orientation == "landscape"
                    else Orientation.PORTRAIT
                )
                lcd.SetOrientation(orientation)
                lcd.DisplayPILImage(frame)
                self.events.put(
                    FrameDisplayed(
                        preset=preset,
                        index=self._state.index,
                        total=self._state.total,
                        frame=frame,
                    )
                )
                self._state.advance()

                next_frame_at += self._interval
                while not self.stop_event.is_set():
                    wait_time = max(0, next_frame_at - time.monotonic())
                    if wait_time <= 0:
                        break
                    if self.stop_event.wait(min(wait_time, 0.1)):
                        break
                    if self._brightness_changed.is_set():
                        self._apply_requested_brightness(lcd)
        except Exception as exc:
            if current_preset is not None:
                message = f"显示预设“{current_preset.name}”时出错：{exc}"
            else:
                message = str(exc)
            logger.exception("Image rotation stopped: %s", message)
            self.events.put(RotationError(message))
        finally:
            if cache is not None:
                logger.info(
                    "Frame cache stopped: hits=%d misses=%d evictions=%d",
                    cache.stats.hits,
                    cache.stats.misses,
                    cache.stats.evictions,
                )
            if lcd is not None:
                try:
                    lcd.closeSerial()
                except Exception as exc:
                    message = f"关闭屏幕连接时出错：{exc}"
                    logger.exception(message)
                    self.events.put(RotationError(message))
            self.events.put(RotationStopped())
