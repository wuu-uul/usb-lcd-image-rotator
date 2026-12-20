# SPDX-License-Identifier: GPL-3.0-or-later
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from turing_rotator import bootstrap
from turing_rotator.bootstrap import missing_dependency_message
from turing_rotator.logging_setup import get_log_directory, setup_logging


class LoggingSetupTests(unittest.TestCase):
    @staticmethod
    def close_handlers():
        root = logging.getLogger()
        for handler in list(root.handlers):
            root.removeHandler(handler)
            try:
                handler.close()
            except OSError:
                pass

    def tearDown(self):
        self.close_handlers()

    def test_writes_log_in_requested_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp) / "logs"
            log_file = setup_logging(directory)
            self.assertEqual(log_file, directory / "app.log")
            self.assertEqual(get_log_directory(), directory)
            logger = logging.getLogger("turing")
            logger.info("test log entry")
            for handler in logging.getLogger().handlers:
                handler.flush()
            self.assertIn("test log entry", log_file.read_text(encoding="utf-8"))
            self.close_handlers()

    def test_falls_back_when_preferred_directory_is_a_file(self):
        with tempfile.TemporaryDirectory() as temp:
            not_a_directory = Path(temp) / "not-a-directory"
            not_a_directory.write_text("x", encoding="utf-8")
            log_file = setup_logging(not_a_directory)
            self.assertIsNotNone(log_file)
            self.assertNotEqual(log_file.parent, not_a_directory)
            self.assertTrue(log_file.exists())
            self.close_handlers()


class BootstrapMessageTests(unittest.TestCase):
    def test_missing_dependency_message_contains_install_command(self):
        message = missing_dependency_message([("pyserial", "No module named serial")])
        self.assertIn("pyserial", message)
        self.assertIn("No module named serial", message)
        self.assertIn("-r requirements.txt", message)
        self.assertIn("--no-cache-dir", message)
        self.assertIn("README.md", message)

    def test_main_reports_missing_dependency_without_starting_gui(self):
        with patch.object(bootstrap, "setup_logging", return_value=None), patch.object(
            bootstrap,
            "find_missing_dependencies",
            return_value=[("pyserial", "No module named serial")],
        ), patch.object(bootstrap, "show_error") as show_error:
            result = bootstrap.main()
        self.assertEqual(result, 1)
        show_error.assert_called_once()
        self.assertIn("pyserial", show_error.call_args.args[1])

    def test_main_starts_gui_when_dependencies_are_present(self):
        with patch.object(bootstrap, "setup_logging", return_value=None), patch.object(
            bootstrap,
            "find_missing_dependencies",
            return_value=[],
        ), patch("turing_rotator.app.run", return_value=0) as run_app:
            result = bootstrap.main()
        self.assertEqual(result, 0)
        run_app.assert_called_once()


if __name__ == "__main__":
    unittest.main()
