"""The model's markdown, consumed as it streams (NOTES-SIMPLE.txt section 5)."""

from __future__ import annotations

import re

from .console import GRAY, escape

BOLD_ON = "\x1b[1m"
BOLD_OFF = "\x1b[22m"
ITALIC_ON = "\x1b[3m"
ITALIC_OFF = "\x1b[23m"
GRAY_ON = escape(GRAY)
GRAY_OFF = "\x1b[39m"

MARKERS = "*_`"

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$")
BULLET = re.compile(r"^(\s*)[-*+]\s+")
RULE = re.compile(r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
BLOCKISH = re.compile(r"^[#>*+\-~`\d.) \t]*$")

INLINE = re.compile(
    r"(?P<code>`[^`\n]+`)"
    r"|(?P<bold>\*\*[^*\n]+\*\*|__[^_\n]+__)"
    r"|(?P<italic>(?<![\w*])\*[^*\n]+\*(?![\w*])"
    r"|(?<!\w)_[^_\n]+_(?!\w))")


def _context(char):
    if char == "*":
        return "*"
    if char.isalnum() or char == "_":
        return "x"
    return ""


def _first_opener(text, start, end):
    """The first marker in text[start:end] that could still open a construct.

    A doubled marker or a backtick always can; a lone `*` or `_` only where
    its lookbehind in INLINE allows one - elsewhere it is plain text and can
    be handed over at once.
    """
    index = start
    while index < end:
        char = text[index]
        index += 1
        if char not in MARKERS:
            continue
        if char == "`" or text.startswith(char * 2, index - 1):
            return index - 1
        before = text[index - 2] if index >= 2 else ""
        word = before.isalnum() or before == "_"
        if not word and (char == "_" or before != "*"):
            return index - 1
    return None


def _opens_block(tail):
    return bool(FENCE.match(tail) or HEADING.match(tail)
                or BULLET.match(tail) or RULE.match(tail))


class Prose:
    def __init__(self, style=True, margin=""):
        self.style = style
        self.margin = margin
        self._pending = ""
        self._fence = None
        self._started = False
        self._after = ""

    def feed(self, chunk):
        self._pending += chunk
        return self._drain(False)

    def finish(self):
        text = self._drain(True)
        self._pending = ""
        self._fence = None
        self._started = False
        self._after = ""
        return text

    def _drain(self, final):
        hold = len(self._pending) if final else self._hold()
        ready, self._pending = self._pending[:hold], self._pending[hold:]

        out = []
        start = 0
        while True:
            index = ready.find("\n", start)
            if index < 0:
                break
            out.append(self._whole(ready[start:index]))
            start = index + 1
        if start < len(ready):
            out.append(self._rest(ready[start:], final))
        return "".join(out)

    def _whole(self, line):
        opening = not self._started
        if opening:
            rendered = self._line(line)
        else:
            rendered = self._inline(line, self._after)
        self._started = False
        self._after = ""
        if rendered is None:
            return ""
        return (self._lead(rendered) if opening else rendered) + "\n"

    def _rest(self, fragment, final):
        opening = not self._started
        if final and opening:
            rendered = self._line(fragment)
            self._started = False
            self._after = ""
            return "" if rendered is None else self._lead(rendered)
        self._started = True
        rendered = self._loose(fragment)
        self._after = fragment[-1]
        return self._lead(rendered) if opening else rendered

    def _hold(self):
        start = self._pending.rfind("\n") + 1
        tail = self._pending[start:]
        fence = self._fence
        for line in self._pending[:start].splitlines():
            marker = FENCE.match(line)
            if marker is not None:
                fence = None if fence else marker.group(1)
        if not tail:
            return len(self._pending)
        if fence is not None:
            return start
        if (start > 0 or not self._started) and (BLOCKISH.match(tail)
                                                 or _opens_block(tail)):
            return start
        before = self._after if start == 0 and self._started else ""
        return start + _settled(tail, before)

    def _loose(self, fragment):
        if self._fence is not None:
            return self._paint(fragment)
        return self._inline(fragment, self._after)

    def _line(self, line):
        fence = FENCE.match(line)
        if fence is not None:
            self._fence = None if self._fence else fence.group(1)
            return None
        if self._fence is not None:
            return self._paint(line)
        if RULE.match(line):
            return self._paint(line)
        heading = HEADING.match(line)
        if heading is not None:
            return self._wrap(heading.group(1), BOLD_ON, BOLD_OFF)
        bullet = BULLET.match(line)
        if bullet is not None:
            return bullet.group(1) + "• " + self._inline(line[bullet.end():])
        return self._inline(line)

    def _inline(self, text, before=""):
        out = []
        index = 0
        context = _context(before)
        offset = len(context)
        for match in INLINE.finditer(context + text):
            if match.start() < offset:
                continue
            out.append(text[index:match.start() - offset])
            body = match.group()
            kind = match.lastgroup
            if kind == "code":
                out.append(self._wrap(body[1:-1], GRAY_ON, GRAY_OFF))
            elif kind == "bold":
                out.append(self._wrap(body[2:-2], BOLD_ON, BOLD_OFF))
            else:
                out.append(self._wrap(body[1:-1], ITALIC_ON, ITALIC_OFF))
            index = match.end() - offset
        out.append(text[index:])
        return "".join(out)

    def _lead(self, text):
        return self.margin + text if text else text

    def _wrap(self, text, on, off):
        return on + text + off if self.style else text

    def _paint(self, text):
        return self._wrap(text, GRAY_ON, GRAY_OFF)


def _settled(tail, before):
    context = _context(before)
    offset = len(context)
    probe = context + tail
    index = offset
    for match in INLINE.finditer(probe):
        if match.start() < offset:
            continue
        spot = _first_opener(probe, index, match.start())
        if spot is not None:
            return spot - offset
        if match.end() == len(probe):
            return match.start() - offset
        index = match.end()
    spot = _first_opener(probe, index, len(probe))
    if spot is not None:
        return spot - offset
    return len(tail)
