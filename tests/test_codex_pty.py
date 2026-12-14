"""Exercise the launcher without Ghostty, a Codex account or a network."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import unittest


LAUNCHER = Path(__file__).resolve().parents[1] / "codex-token.py"
ARGS = ["resume", "--last", "a prompt with spaces"]
TITLE = b"\033]0;codex | Context 50% used\007"


class CodexLauncherTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        fake = Path(directory.name) / "codex"
        fake.write_text(f"""#!/usr/bin/env python3
import json, os, sys
print(json.dumps(sys.argv[1:]), end="")
if os.isatty(0) and os.isatty(1):
    print({TITLE!r}.decode(), end="", flush=True)
    assert os.get_terminal_size() == (110, 30)
    assert input() == "test input"
sys.exit(23)
""")
        fake.chmod(0o755)
        self.env = dict(os.environ, PATH=directory.name + os.pathsep + os.environ["PATH"])
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 110, 0, 0))
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)

    def launch(self, stdin, stdout):
        # On macOS, restoring the terminal with TCSADRAIN waits for a reader.
        output = bytearray()
        sent = False
        with ThreadPoolExecutor(max_workers=1) as pool:
            child = pool.submit(subprocess.run, [LAUNCHER, *ARGS], stdin=stdin,
                                stdout=stdout, stderr=subprocess.PIPE, env=self.env, timeout=10)
            while not child.done() or select.select([self.master], [], [], 0)[0]:
                if select.select([self.master], [], [], 0.05)[0]:
                    output.extend(os.read(self.master, 4096))
                    if not sent and TITLE in output:
                        os.write(self.master, b"test input\n")
                        sent = True
            result = child.result()
        self.assertEqual(result.returncode, 23, result.stderr)
        return result.stdout if stdout == subprocess.PIPE else output

    def test_context_and_cleanup(self):
        before = termios.tcgetattr(self.slave)
        output = self.launch(self.slave, self.slave)
        after = termios.tcgetattr(self.slave)
        # Switching back to canonical mode can set the kernel's pending-input bit.
        for attrs in (before, after):
            attrs[3] &= ~getattr(termios, "PENDIN", 0)
        self.assertEqual(after, before)
        self.assertIn(json.dumps(ARGS)[1:-1].encode(), output)
        self.assertIn(b"tui.terminal_title", output)
        self.assertIn(b"context-used", output)
        self.assertIn(TITLE, output)
        # 50% encodes as 125 (0x7d) with checksum 7 ^ 13 ^ 5 = 15.
        self.assertLess(output.index(b"\033]12;#f5b000\007"),
                        output.index(b"\033]12;#ffb70d\007"))
        self.assertTrue(output.endswith(b"\033]112\007"), output)

    def test_redirected_streams_pass_through(self):
        for stdin, stdout in [(self.slave, subprocess.PIPE), (subprocess.PIPE, self.slave)]:
            with self.subTest(stdin=stdin, stdout=stdout):
                self.assertEqual(self.launch(stdin, stdout), json.dumps(ARGS).encode())
