# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from turing_rotator.ui.main_window import ImageRotator


class FakeStatusVar:
    def __init__(self):
        self.value = ""

    def set(self, value):
        self.value = value


class EditGuardTests(unittest.TestCase):
    def make_window(self, worker):
        window = ImageRotator.__new__(ImageRotator)
        window.worker = worker
        window.status_var = FakeStatusVar()
        return window

    def test_editing_is_blocked_while_a_worker_exists(self):
        window = self.make_window(object())
        self.assertFalse(window._can_edit())
        self.assertIn("轮换进行中", window.status_var.value)

    def test_editing_is_allowed_when_no_worker_exists(self):
        window = self.make_window(None)
        self.assertTrue(window._can_edit())
        self.assertEqual(window.status_var.value, "")

    def test_mutating_methods_stop_before_touching_ui(self):
        window = self.make_window(object())
        window._delete_selected()
        window._paste_selected()
        window._rename_selected()
        window._create_group()
        self.assertIn("轮换进行中", window.status_var.value)


if __name__ == "__main__":
    unittest.main()
