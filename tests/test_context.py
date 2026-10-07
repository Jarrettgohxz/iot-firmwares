"""`context` - the window `:sum` reads, shown without the model."""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from iotsec.commands import SUM_MAX_CHARS, SUM_MAX_LINES
from iotsec.core import CommandError, clear_registry
from tests.support import BARE_ENV, fresh_registry, make_session, output

SETTINGS = {"model": "test/model"}
ENV = {"IOTSEC_API_KEY": "sk-test"}


def chunk(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


class FakeLitellm:
    def __init__(self):
        self.calls = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        yield chunk("ok")


def fake_provider():
    return mock.patch.dict(sys.modules, {"litellm": FakeLitellm()})


class ContextTest(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        clear_registry()

    def session(self, **kwargs):
        session = make_session(settings=SETTINGS, env=ENV, **kwargs)
        session.print("boot log line")
        session.print("more output")
        return session

    async def test_what_it_shows_is_exactly_what_sum_sends(self):
        session = self.session()
        with fake_provider():
            await session.dispatch(":sum what failed")
            payload = sys.modules["litellm"].calls[0]["messages"][-1]["content"]

        before = output(session)
        await session.dispatch("context")
        shown = output(session)[len(before):]

        self.assertIn(shown.strip(), payload)
        self.assertIn("boot log line", shown)

    async def test_looking_does_not_change_what_you_are_looking_at(self):
        session = self.session()
        before = session.buffer.snapshot(SUM_MAX_LINES, SUM_MAX_CHARS)
        await session.dispatch("context")
        await session.dispatch("context")
        self.assertEqual(session.buffer.snapshot(SUM_MAX_LINES, SUM_MAX_CHARS),
                         before)

    async def test_output_is_shown_verbatim_rather_than_as_command_examples(self):
        session = self.session(terminal=True)
        session.print("run `binwalk -e` on it")
        await session.dispatch("context")
        self.assertIn("`binwalk -e`", output(session))

    async def test_an_empty_buffer_says_so_and_stays_empty(self):
        session = make_session(settings=SETTINGS, env=ENV)
        await session.dispatch("context")
        self.assertIn("(nothing buffered yet)", output(session))
        self.assertEqual(session.buffer.snapshot(SUM_MAX_LINES, SUM_MAX_CHARS),
                         "")

    async def test_it_takes_no_argument(self):
        session = self.session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("context now")
        self.assertIn("takes no argument", caught.exception.message)

    async def test_it_is_listed_as_a_global_and_works_at_every_layer(self):
        session = self.session()
        await session.dispatch("help")
        self.assertIn("context", output(session))

        fresh_registry()
        session.enter_module("chat")
        before = output(session)
        await session.dispatch("context")
        self.assertIn("boot log line", output(session)[len(before):])


class ScrollbackTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_the_window_is_bounded_and_says_what_it_dropped(self):
        session = make_session(settings=SETTINGS, env=ENV)
        for index in range(SUM_MAX_LINES + 50):
            session.print("line %d %s" % (index, "x" * 100))
        before = output(session)
        await session.dispatch("context")
        shown = output(session)[len(before):]
        self.assertIn("... [elided", shown)
        self.assertIn("line %d " % (SUM_MAX_LINES + 49), shown)
        self.assertNotIn("line 0 ", shown)


class NoBufferTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_it_refuses_rather_than_crashing(self):
        session = make_session(settings=SETTINGS, env=ENV)
        session.buffer = None
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("context")
        self.assertIn("no output buffer", caught.exception.message)


class BareEnvTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_a_model_is_not_needed_to_look(self):
        session = make_session(env=BARE_ENV)
        session.print("some output")
        await session.dispatch("context")
        self.assertIn("some output", output(session))


if __name__ == "__main__":
    unittest.main()
