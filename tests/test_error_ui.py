"""Copyable error reports for support and bug fixing."""

import unittest

from slideshow.error_ui import format_error_details


class ErrorReportTests(unittest.TestCase):
    def test_report_contains_traceback_version_and_environment(self):
        try:
            raise ValueError("broken audio edit")
        except ValueError as error:
            details = format_error_details("Test failure", type(error), error,
                                           error.__traceback__)
        self.assertIn("Slideshow Video Creator Pro - error report", details)
        self.assertIn("ValueError", details)
        self.assertIn("broken audio edit", details)
        self.assertIn("Traceback:", details)
        self.assertIn("Version:", details)
        self.assertIn("Platform:", details)
        self.assertIn("test_error_ui", details)


if __name__ == "__main__":
    unittest.main()
