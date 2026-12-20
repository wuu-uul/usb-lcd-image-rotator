# SPDX-License-Identifier: GPL-3.0-or-later
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from turing_rotator.events import (
    ExitRequested,
    FrameDisplayed,
    PresetDamaged,
    RestoreWindow,
    RotationError,
)
from turing_rotator.models import ImagePreset
from turing_rotator.rotation import RotationState, RotationWorker
from turing_rotator.store import PresetStore
from turing_rotator.tray import TrayController


def preset(identifier):
    return ImagePreset(
        identifier=identifier,
        name=identifier,
        source="source.png",
        filename=f"{identifier}.png",
    )


class RotationStateTests(unittest.TestCase):
    def test_total_tracks_active_frames(self):
        state = RotationState([preset("one"), preset("two"), preset("three")])
        self.assertEqual(state.total, 3)
        state.advance()
        self.assertEqual(state.current.identifier, "two")
        self.assertTrue(state.drop_current())
        self.assertEqual(state.total, 2)
        self.assertEqual(state.current.identifier, "three")

    def test_dropping_last_frame_wraps_to_first(self):
        state = RotationState([preset("one"), preset("two")])
        state.advance()
        self.assertTrue(state.drop_current())
        self.assertEqual(state.current.identifier, "one")
        self.assertFalse(state.drop_current())

    def test_empty_rotation_is_rejected(self):
        with self.assertRaises(ValueError):
            RotationState([])


class TrayCallbacksTests(unittest.TestCase):
    def test_callbacks_only_enqueue_requests(self):
        events = queue.Queue()
        tray = TrayController(events)
        tray._request_restore()
        tray._request_exit()
        self.assertIsInstance(events.get_nowait(), RestoreWindow)
        self.assertIsInstance(events.get_nowait(), ExitRequested)
        self.assertTrue(events.empty())


class FakeLcd:
    instances = []

    def __init__(self, com_port, display_width, display_height):
        self.com_port = com_port
        self.display_width = display_width
        self.display_height = display_height
        self.brightness = None
        self.frames = []
        self.closed = False
        FakeLcd.instances.append(self)

    def InitializeComm(self):
        pass

    def SetBrightness(self, level):
        self.brightness = level

    def SetOrientation(self, orientation):
        self.orientation = orientation

    def DisplayPILImage(self, image):
        self.frames.append(image.size)

    def closeSerial(self):
        self.closed = True


class RotationWorkerTests(unittest.TestCase):
    def test_runtime_damage_is_reported_and_skipped_with_updated_total(self):
        FakeLcd.instances = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = PresetStore(root)
            valid = store.add(
                [],
                "Valid",
                Path("source.png"),
                Image.new("RGB", (320, 480), "red"),
                "portrait",
            )[0]
            broken = ImagePreset(
                identifier="broken",
                name="Broken",
                source="source.png",
                filename="missing.png",
                orientation="portrait",
            )
            events = queue.Queue()
            stop_event = threading.Event()
            worker = RotationWorker(
                presets=[valid, broken],
                interval=0.01,
                com_port="AUTO",
                store=store,
                events=events,
                stop_event=stop_event,
                initial_brightness=50,
            )
            with patch("turing_rotator.rotation.SafeLcdCommRevA", FakeLcd):
                worker.start()
                saw_damaged = False
                saw_updated_total = False
                error = None
                deadline = time.monotonic() + 5
                try:
                    while time.monotonic() < deadline:
                        try:
                            event = events.get(timeout=0.2)
                        except queue.Empty:
                            continue
                        if isinstance(event, PresetDamaged):
                            saw_damaged = True
                        elif isinstance(event, FrameDisplayed) and event.total == 1:
                            saw_updated_total = True
                            break
                        elif isinstance(event, RotationError):
                            error = event.message
                            break
                finally:
                    stop_event.set()
                    worker.join(timeout=3)

            self.assertIsNone(error)
            self.assertTrue(saw_damaged)
            self.assertTrue(saw_updated_total)
            self.assertFalse(worker.is_alive())
            self.assertTrue(FakeLcd.instances)
            self.assertTrue(FakeLcd.instances[0].closed)


if __name__ == "__main__":
    unittest.main()
