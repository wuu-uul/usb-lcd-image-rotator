# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from turing_rotator.ui.widgets import clamp_window_geometry


class WindowGeometryTests(unittest.TestCase):
    def test_keeps_a_visible_geometry(self):
        self.assertEqual(
            clamp_window_geometry(980, 650, 100, 100, 760, 560, 0, 0, 1920, 1080),
            (980, 650, 100, 100),
        )

    def test_moves_an_off_screen_window_back(self):
        self.assertEqual(
            clamp_window_geometry(980, 650, 5000, -500, 760, 560, 0, 0, 1920, 1080),
            (980, 650, 940, 0),
        )

    def test_supports_a_negative_virtual_screen_origin(self):
        self.assertEqual(
            clamp_window_geometry(800, 600, -3000, 100, 760, 560, -1920, 0, 3840, 1080),
            (800, 600, -1920, 100),
        )

    def test_respects_minimum_size(self):
        self.assertEqual(
            clamp_window_geometry(100, 100, 0, 0, 760, 560, 0, 0, 1920, 1080),
            (760, 560, 0, 0),
        )


if __name__ == "__main__":
    unittest.main()
