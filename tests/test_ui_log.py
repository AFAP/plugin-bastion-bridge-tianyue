"""GUI 日志采集通道测试。"""

import io
import sys
import unittest
from unittest.mock import patch

import ui_log


class UiLogBusTests(unittest.TestCase):
    def test_sgr_colors_are_preserved_and_control_characters_escaped(self):
        bus = ui_log.UiLogBus()

        bus.write("\x1b[31mred\x1b[0m\x00\r\nnext")

        self.assertEqual("\x1b[31mred\x1b[0m\\x00\nnext", bus.drain())

    def test_non_sgr_ansi_sequences_are_removed(self):
        bus = ui_log.UiLogBus()

        bus.write("\x1b[2Jclear\x1b[?25l")

        self.assertEqual("clear", bus.drain())

    def test_pending_output_is_bounded(self):
        bus = ui_log.UiLogBus()
        with patch.object(ui_log, "MAX_PENDING_CHARS", 50):
            bus.write("a" * 100)

        self.assertEqual(50, len(bus.drain()))

    def test_capture_redirects_streams_and_restores_them(self):
        original_out, original_err = sys.stdout, sys.stderr

        with ui_log.capture_console() as bus:
            print("via-stdout")
            sys.stderr.write("via-stderr\n")
            self.assertIsInstance(sys.stdout, ui_log.UiStream)
            self.assertIsInstance(sys.stderr, ui_log.UiStream)

        self.assertIs(sys.stdout, original_out)
        self.assertIs(sys.stderr, original_err)
        captured = bus.drain()
        self.assertIn("via-stdout", captured)
        self.assertIn("via-stderr", captured)

    def test_stream_interface_is_safe_for_logging_libraries(self):
        stream = ui_log.UiStream(ui_log.UiLogBus(), "test")

        self.assertFalse(stream.isatty())
        self.assertFalse(stream.readable())
        self.assertTrue(stream.writable())
        self.assertFalse(stream.seekable())
        stream.reconfigure(encoding="utf-8")
        stream.flush()
        with self.assertRaises(io.UnsupportedOperation):
            stream.fileno()


if __name__ == "__main__":
    unittest.main()
