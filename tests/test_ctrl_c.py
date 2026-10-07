"""What Ctrl-C means to the process, which is not what it looks like."""

from __future__ import annotations

import asyncio
import io
import os
import signal
import unittest
from unittest import mock

import main as main_module
from iotsec import session as session_module
from iotsec.buffer import OutputBuffer
from iotsec.config import Config
from iotsec.console import Console
from iotsec.core import CommandError, install_ctrl_c
from tests.support import BARE_ENV


class SignalTestCase(unittest.TestCase):
    def setUp(self):
        self.original = signal.getsignal(signal.SIGINT)

    def tearDown(self):
        signal.signal(signal.SIGINT, self.original)


class HandlerTest(SignalTestCase):
    def test_it_raises_rather_than_cancelling(self):
        install_ctrl_c()
        with self.assertRaises(KeyboardInterrupt):
            os.kill(os.getpid(), signal.SIGINT)

    def test_the_interrupt_reaches_the_coroutine_that_is_running(self):
        install_ctrl_c()
        seen = []

        async def work():
            try:
                os.kill(os.getpid(), signal.SIGINT)
                seen.append("carried on")
            except KeyboardInterrupt:
                seen.append("interrupted")
                raise CommandError("cancelled")

        with self.assertRaises(CommandError):
            asyncio.run(work())
        self.assertEqual(seen, ["interrupted"])


class AsyncioRunTest(SignalTestCase):
    def test_asyncio_run_takes_sigint_over_when_it_is_left_the_default(self):
        signal.signal(signal.SIGINT, signal.default_int_handler)
        seen = []

        async def work():
            os.kill(os.getpid(), signal.SIGINT)
            seen.append("ran to the end")

        with self.assertRaises(KeyboardInterrupt):
            asyncio.run(work())
        self.assertEqual(seen, ["ran to the end"])

    def test_it_leaves_a_handler_of_ours_alone(self):
        install_ctrl_c()
        self.assertIsNot(signal.getsignal(signal.SIGINT),
                         signal.default_int_handler)


class MainWiringTest(SignalTestCase):
    def _run_main(self, on_run):
        console = Console(buffer=OutputBuffer(), stream=io.StringIO())
        config = Config(env=BARE_ENV)

        def do_not_run_the_repl(coro):
            on_run()
            coro.close()

        with mock.patch.object(main_module.Config, "load", return_value=config), \
                mock.patch.object(main_module, "Console",
                                  lambda **kwargs: console), \
                mock.patch.object(main_module, "load_modules",
                                  return_value=([], [])), \
                mock.patch.object(main_module.asyncio, "run",
                                  do_not_run_the_repl):
            main_module.main([])

    def test_the_handler_is_in_place_before_the_loop_starts(self):
        install_ctrl_c()
        expected = signal.getsignal(signal.SIGINT)
        seen = {}

        self._run_main(lambda: seen.setdefault("handler",
                                               signal.getsignal(signal.SIGINT)))
        self.assertIs(seen["handler"], expected)
        self.assertIs(seen["handler"], session_module._interrupt)


if __name__ == "__main__":
    unittest.main()
