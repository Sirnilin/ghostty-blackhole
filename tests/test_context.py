"""Codex terminal titles and the shared shader protocol."""

from pathlib import Path
import runpy
import unittest

from blackhole_cursor import cursor_color

ROOT = Path(__file__).resolve().parents[1]
ContextStream = runpy.run_path(str(ROOT / "codex-token.py"))["ContextStream"]


class ContextTest(unittest.TestCase):
    def test_title_split_at_every_byte(self):
        title = b"\033]0;codex | Context 4% used\007"
        data = b"\033[?25l" + title + b"\033[?25h"
        expected = b"\033[?25l" + title + b"\033]12;#ffb00a\007\033[?25h"
        for split in range(len(data) + 1):
            stream = ContextStream()
            self.assertEqual(stream.feed(data[:split]) + stream.feed(data[split:]), expected)

    def test_updates_and_fresh_thread(self):
        full = b"\033]0;codex | Context 100% used\033\\"
        fresh = b"\033]0;codex\007"
        stream = ContextStream()
        self.assertEqual(stream.feed(full + fresh),
                         full + b"\033]12;#f0bf0a\007" + fresh + b"\033]12;#f5b000\007")
        self.assertEqual(stream.feed(b"next draw"), b"next draw")

    def test_unrelated_output_is_unchanged(self):
        data = (b"Context 42% used\r\n\033]0;other | Context 42% used\007"
                b"\033]0;codex | Context 101% used\007\033]0;codex | Context 1% used")
        self.assertEqual(ContextStream().feed(data), data)

    def test_claude_uses_the_same_signal(self):
        apply = runpy.run_path(str(ROOT / "claude-token.py"))["apply"]
        emitted = []
        apply.__globals__["emit"] = emitted.append
        for level in (0, 0.5, 1, -1):
            apply(level)
        self.assertEqual(emitted, [b"\033]12;#f5b000\007", b"\033]12;#ffb70d\007",
                                   b"\033]12;#f0bf0a\007", b"\033]112\007"])
        self.assertEqual(cursor_color(1.1), emitted[2])
