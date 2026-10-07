"""Terminal output: one sink, two paths (NOTES-SIMPLE.txt section 5)."""

from __future__ import annotations

import re
import shutil
import sys

MAROON = "#CD5C5C"

GRAY = "#808080"

BACKTICKED = re.compile(r"`([^`\n]+)`")


def gray_commands(text):
    return BACKTICKED.sub(lambda match: colorize(match.group(1), GRAY), text)


def escape(color):
    red, green, blue = (int(color[index:index + 2], 16) for index in (1, 3, 5))
    return "\x1b[38;2;%d;%d;%dm" % (red, green, blue)


def colorize(text, color=MAROON):
    return "%s%s\x1b[0m" % (escape(color), text)


class Console:
    def __init__(self, buffer=None, stream=None):
        self.buffer = buffer
        self.stream = stream if stream is not None else sys.stdout
        self._written = False
        self._status = ""
        self._rich = None
        try:
            from rich.console import Console as RichConsole
        except ImportError:
            pass
        else:
            self._rich = RichConsole(file=self.stream, markup=False,
                                     highlight=False, soft_wrap=True)

    def print(self, text="", end="\n"):
        self._write(text, end)
        if self.buffer is not None:
            self.buffer.write_chunk(text + end)

    def show(self, text="", end="\n"):
        self._write(self.mark_commands(text), end)

    def raw(self, text="", end="\n"):
        self._write(text, end)

    def status(self, text=""):
        if not self.is_terminal:
            return
        written = self.paint(text, GRAY) if text else ""
        self.stream.write("\r" + " " * len(self._status) + "\r" + written)
        self._status = text
        self._flush()

    def _write(self, text, end):
        self._written = True
        if self._rich is not None:
            self._rich.print(text, end=end)
            return
        self.stream.write(text + end)
        self._flush()

    def _flush(self):
        try:
            self.stream.flush()
        except (AttributeError, ValueError):
            pass

    def clear(self):
        if self.is_terminal:
            self._write("\x1b[2J\x1b[H", "")

    @property
    def is_terminal(self):
        try:
            return bool(self.stream.isatty())
        except (AttributeError, ValueError):
            return False

    def paint(self, text, color=MAROON):
        return colorize(text, color) if self.is_terminal else text

    def mark_commands(self, text):
        return gray_commands(text) if self.is_terminal else text

    def take_written(self):
        written, self._written = self._written, False
        return written

    @property
    def width(self):
        if self._rich is not None:
            return self._rich.width
        return shutil.get_terminal_size().columns

    @property
    def has_rich(self):
        return self._rich is not None
