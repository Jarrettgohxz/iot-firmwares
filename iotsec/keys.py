"""The keyboard: the key that stops a wait, and the signal that carries it (NOTES-SIMPLE.txt section 6)."""

from __future__ import annotations

import contextlib
import os
import select
import signal
import sys
import termios
import threading
import tty


SEQUENCE_GRACE = 0.05
POLL = 0.05


_waiting = False
_escaped = False


def swallowing_ctrl_c():
    return _waiting and not _escaped


def request_cancel():
    global _escaped
    _escaped = True
    os.kill(os.getpid(), signal.SIGINT)


@contextlib.contextmanager
def cancel_on_escape(fd=None):
    global _waiting, _escaped
    fd = _standard_input() if fd is None else fd
    watcher = _Watcher(fd) if _is_terminal(fd) else None
    _waiting, _escaped = watcher is not None, False
    if watcher is not None:
        watcher.start()
    try:
        yield
    finally:
        _waiting = False
        if watcher is not None:
            watcher.stop()


def prompt_bindings():
    from prompt_toolkit.key_binding import KeyBindings

    bindings = KeyBindings()

    @bindings.add("escape")
    def _escape(event):
        event.app.exit(exception=KeyboardInterrupt())

    return bindings


class _Watcher:
    def __init__(self, fd):
        self.fd = fd
        self.attrs = None
        self.done = threading.Event()
        self.thread = None

    def start(self):
        self.attrs = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        self.thread = threading.Thread(target=self._read, daemon=True,
                                       name="iotsec-escape")
        self.thread.start()

    def stop(self):
        self.done.set()
        if self.thread is not None:
            self.thread.join(1.0)
        try:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.attrs)
        except (OSError, ValueError):
            pass

    def _read(self):
        try:
            _read_escape(self.fd, self.done)
        except (OSError, ValueError):
            pass


def _read_escape(fd, done):
    while not done.is_set():
        try:
            if not select.select([fd], [], [], POLL)[0]:
                continue
            data = os.read(fd, 32)
        except OSError:
            return
        if not data:
            return
        if data != b"\x1b":
            continue
        try:
            more = select.select([fd], [], [], SEQUENCE_GRACE)[0]
            if more and not os.read(fd, 32).startswith(b"\x1b"):
                continue
        except OSError:
            return
        request_cancel()
        return


def _standard_input():
    try:
        return sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return None


def _is_terminal(fd):
    if fd is None:
        return False
    try:
        return os.isatty(fd)
    except (OSError, ValueError):
        return False
