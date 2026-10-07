"""Inline asides: the short lines the tool drops into the middle of output."""

from __future__ import annotations

import io
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from iotsec.commands import WAITING
from iotsec.console import GRAY, Console, colorize
from iotsec.core import clear_registry
from tests.support import TerminalStream, make_session, output

SETTINGS = {"model": "test/model"}
ENV = {"IOTSEC_API_KEY": "sk-test"}

NO_REPLY = "(no reply)"
EMPTY = "(nothing buffered yet)"


def chunk(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


class FakeLitellm:
    def __init__(self, chunks=()):
        self.chunks = list(chunks)

    def completion(self, **kwargs):
        return iter(self.chunks)


def fake_provider(chunks=()):
    return mock.patch.dict(sys.modules, {"litellm": FakeLitellm(chunks)})


def grey(text):
    return colorize(text, GRAY)


class NoteTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    def session(self, terminal=False):
        return make_session(settings=SETTINGS, env=ENV, terminal=terminal)

    async def test_the_waiting_line_is_grey(self):
        session = self.session(terminal=True)
        with fake_provider([chunk("an answer")]):
            await session.dispatch(":ask hi")
        self.assertIn(grey(WAITING), output(session))

    async def test_an_empty_reply_is_grey(self):
        session = self.session(terminal=True)
        with fake_provider([]):
            await session.dispatch(":ask hi")
        self.assertIn(grey(NO_REPLY), output(session))

    async def test_an_empty_buffer_is_grey(self):
        session = self.session(terminal=True)
        await session.dispatch("context")
        self.assertIn(grey(EMPTY), output(session))

    async def test_a_pipe_gets_the_words_and_no_escapes(self):
        session = self.session()
        await session.dispatch("context")
        text = output(session)
        self.assertIn(EMPTY, text)
        self.assertNotIn("\x1b[", text)

    async def test_a_note_never_enters_the_buffer(self):
        session = self.session(terminal=True)
        await session.dispatch("context")
        with fake_provider([]):
            await session.dispatch(":ask hi")
        snapshot = session.buffer.snapshot()
        for note in (EMPTY, NO_REPLY, WAITING):
            self.assertNotIn(note, snapshot)


class StatusTest(unittest.TestCase):
    def console(self, terminal):
        stream = TerminalStream() if terminal else io.StringIO()
        return Console(stream=stream), stream

    def test_the_erasure_is_padded_to_the_printable_length(self):
        console, stream = self.console(terminal=True)
        console.status(WAITING)
        console.status()
        text = stream.getvalue()
        self.assertIn(" " * len(WAITING), text)
        self.assertTrue(text.endswith("\r"), repr(text[-20:]))

    def test_a_pipe_is_never_drawn_on(self):
        console, stream = self.console(terminal=False)
        console.status(WAITING)
        console.status()
        self.assertEqual(stream.getvalue(), "")

    def test_drawing_the_wait_is_not_something_the_command_said(self):
        console, _ = self.console(terminal=True)
        console.status(WAITING)
        self.assertFalse(console.take_written())


if __name__ == "__main__":
    unittest.main()
