"""The rolling output buffer that backs ":sum" (NOTES-SIMPLE.txt section 5)."""

from __future__ import annotations

import collections
import re

_ANSI = re.compile(
    r"\x1b\[[0-9;?:]*[ -/]*[@-~]"
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|\x1b[()#][0-9A-Za-z]?"
    r"|\x1b[@-Z\\-_]"
)


def strip_ansi(text):
    return _ANSI.sub("", text)


DEFAULT_MAX_LINES = 1000


class OutputBuffer:
    def __init__(self, maxlen=DEFAULT_MAX_LINES):
        self.maxlen = maxlen
        self._lines = collections.deque(maxlen=maxlen)
        self._partial = ""

    def write_chunk(self, text):
        if not text:
            return
        parts = text.split("\n")
        if len(parts) == 1:
            self._partial += text
            return
        self._lines.append(self._partial + parts[0])
        for part in parts[1:-1]:
            self._lines.append(part)
        self._partial = parts[-1]

    def record(self, line):
        if self._partial:
            self._lines.append(self._partial)
            self._partial = ""
        self._lines.append(line)

    def snapshot(self, max_lines=200, max_chars=4000):
        lines = list(self._lines)
        if self._partial:
            lines.append(self._partial)
        if max_lines and len(lines) > max_lines:
            lines = lines[-max_lines:]

        text = strip_ansi("\n".join(lines))
        if max_chars and len(text) > max_chars:
            head_chars = max_chars // 2
            tail_chars = max_chars - head_chars
            head = text[:head_chars]
            tail = text[len(text) - tail_chars:]
            dropped = text.count("\n", len(head), len(text) - len(tail))
            marker = "\n... [elided %d lines] ...\n" % dropped
            text = head + marker + tail
        return text

    def __len__(self):
        return len(self._lines) + (1 if self._partial else 0)

    def clear(self):
        self._lines.clear()
        self._partial = ""
