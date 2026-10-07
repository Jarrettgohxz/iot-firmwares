"""Where a failure goes when the REPL reports it."""

from __future__ import annotations

import io
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import main as main_module
from iotsec.buffer import OutputBuffer
from iotsec.config import Config
from iotsec.console import Console
from iotsec.core import Module, clear_registry, register_module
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
        yield chunk("the reply")


def fake_provider():
    return mock.patch.dict(sys.modules, {"litellm": FakeLitellm()})


class ReportedErrorTest(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        clear_registry()

    async def test_a_command_error_is_written_and_buffered(self):
        session = make_session(inputs=["nonsense", "exit"])
        await session.run()
        self.assertIn("error: unknown command 'nonsense'", output(session))
        self.assertIn("error: unknown command 'nonsense'",
                      session.buffer.snapshot())

    async def test_a_hint_is_buffered_beside_its_error(self):
        session = make_session(inputs=["set", "exit"])
        await session.run()
        snapshot = session.buffer.snapshot()
        self.assertIn("error: set is not valid here", snapshot)
        self.assertIn("hint: `load <module>` first", snapshot)

    async def test_an_unhandled_failure_is_buffered_too(self):
        async def explode(session, line):
            raise RuntimeError("the model exploded")

        register_module(Module(name="demo", description="a demo module",
                               on_plain=explode))
        session = make_session(inputs=["demo", "boom", "exit"])
        await session.run()
        self.assertIn("error: RuntimeError: the model exploded",
                      session.buffer.snapshot())

    async def test_a_note_about_a_command_that_succeeded_stays_chrome(self):
        fresh_registry()
        session = make_session(inputs=["chat with-extra-args", "exit"])
        await session.run()
        self.assertIn("takes no argument", output(session))
        self.assertNotIn("takes no argument", session.buffer.snapshot())

    async def test_the_hint_is_still_marked_and_the_buffer_is_still_clean(self):
        session = make_session(inputs=["set", "exit"], terminal=True)
        await session.run()
        self.assertIn("\x1b[", output(session))
        self.assertIn("hint: load <module> first", session.buffer.snapshot())
        self.assertNotIn("\x1b[", session.buffer.snapshot())


class SummerisableErrorTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_sum_carries_an_error_the_user_just_hit(self):
        session = make_session(inputs=["nonsense"], settings=SETTINGS, env=ENV)
        await session.run()
        with fake_provider():
            await session.dispatch(":sum what went wrong")
            payload = sys.modules["litellm"].calls[0]["messages"][-1]["content"]
        self.assertIn("unknown command 'nonsense'", payload)

    async def test_context_shows_it_too(self):
        session = make_session(inputs=["nonsense"], settings=SETTINGS, env=ENV)
        await session.run()
        before = output(session)
        await session.dispatch("context")
        self.assertIn("error: unknown command 'nonsense'",
                      output(session)[len(before):])


class StartupProblemTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    def _run_main(self, problems):
        config = Config(env=BARE_ENV)
        config.problems.extend(problems)
        built = {}
        real_console = main_module.Console

        def console_with_stream(buffer=None, stream=None):
            console = real_console(buffer=buffer, stream=io.StringIO())
            built["console"] = console
            return console

        def do_not_run_the_repl(coro):
            coro.close()

        with mock.patch.object(main_module.Config, "load", return_value=config), \
                mock.patch.object(main_module, "Console", console_with_stream), \
                mock.patch.object(main_module, "load_modules",
                                  return_value=([], [])), \
                mock.patch.object(main_module.asyncio, "run",
                                  do_not_run_the_repl):
            main_module.main([])
        return built["console"]

    async def test_a_config_problem_reaches_the_buffer(self):
        console = self._run_main(["unknown setting 'nope' (ignored)"])
        self.assertIn("config: unknown setting 'nope' (ignored)",
                      console.buffer.snapshot())

    async def test_the_greeting_beside_it_does_not(self):
        console = self._run_main(["unknown setting 'nope' (ignored)"])
        self.assertNotIn("modules [", console.buffer.snapshot())


class ConsolePathTest(unittest.TestCase):
    def test_a_problem_printed_before_the_loop_is_kept(self):
        console = Console(buffer=OutputBuffer(), stream=io.StringIO())
        console.print("config: unknown setting 'nope' (ignored)")
        console.show("start   [ try `help` ]")
        self.assertIn("unknown setting", console.buffer.snapshot())
        self.assertNotIn("try", console.buffer.snapshot())


if __name__ == "__main__":
    unittest.main()
