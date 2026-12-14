#!/usr/bin/env python3
"""Run the Codex TUI and mirror its context percentage to blackhole.glsl."""

import errno
import fcntl
import os
import pty
import re
import select
import signal
import sys
import termios
import tty

from blackhole_cursor import cursor_color

# Codex writes OSC 0 to a terminal only. Keep the title predictable even
# when the active thread has no usage yet (just "codex" in that case).
TITLE_CONFIG = 'tui.terminal_title=["app-name","context-used"]'
TITLE = re.compile(rb"\033\]0;codex(?: \| Context ([0-9]{1,3})% used)?(?:\007|\033\\)")


class ContextStream:
    """Pass all bytes through, inserting OSC 12 only after complete titles."""

    def __init__(self):
        self.tail = b""

    def feed(self, chunk):
        # A PTY read can split an escape anywhere. Look back at most one
        # title, without delaying any bytes or replaying an earlier match.
        data = self.tail + chunk
        start = len(self.tail)
        self.tail = data[-40:]
        out = bytearray()
        for match in TITLE.finditer(data):
            if match.end() <= start:
                continue
            percent = int(match[1] or 0)
            if percent <= 100:
                out.extend(data[start:match.end()])
                out.extend(cursor_color(percent / 100))
                start = match.end()
        out.extend(data[start:])
        return out


def write_all(fd, data):
    while data:
        data = data[os.write(fd, data):]


def relay(master):
    stream = ContextStream()
    # A large paste can fill the input queue while a busy TUI is blocked
    # writing a redraw. Keep draining output and buffer just one input chunk.
    os.set_blocking(master, False)
    pending = b""
    while True:
        readers = [master] if pending else [master, 0]
        ready, writable, _ = select.select(readers, [master] if pending else [], [])
        if 0 in ready:
            pending = os.read(0, 4096)
            if not pending:
                return
        try:
            if master in ready:
                chunk = os.read(master, 65536)
                if not chunk:
                    return
                write_all(1, stream.feed(chunk))
            if master in writable:
                pending = pending[os.write(master, pending):]
        except BlockingIOError:
            continue
        except OSError as exc:
            if exc.errno == errno.EIO:  # Linux signals PTY EOF this way.
                return
            raise


def main(args):
    if not (os.isatty(0) and os.isatty(1)):
        os.execvp("codex", ["codex", *args])

    attrs = termios.tcgetattr(0)
    size = fcntl.ioctl(0, termios.TIOCGWINSZ, bytes(8))
    pid, master = pty.fork()
    if pid == 0:
        try:
            fcntl.ioctl(0, termios.TIOCSWINSZ, size)
            os.execvp("codex", ["codex", "-c", TITLE_CONFIG, *args])
        except OSError as exc:
            print(f"codex: {exc.strerror}", file=sys.stderr)
            os._exit(127)

    def resize(*_):
        current = fcntl.ioctl(0, termios.TIOCGWINSZ, bytes(8))
        fcntl.ioctl(master, termios.TIOCSWINSZ, current)

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGWINCH, resize)
    signal.signal(signal.SIGINT, terminate)
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGHUP, terminate)
    try:
        resize()
        tty.setraw(0, termios.TCSANOW)
        write_all(1, cursor_color(0))
        relay(master)
    finally:
        signal.signal(signal.SIGWINCH, signal.SIG_DFL)
        os.close(master)
        termios.tcsetattr(0, termios.TCSADRAIN, attrs)
        write_all(1, cursor_color(-1))
    status = os.waitpid(pid, 0)[1]
    return 128 + os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
