"""Esc, which is not a signal, and the thread that makes it one."""

from __future__ import annotations

import contextlib
import io
import os
import pty
import select
import signal
import termios
import time
import unittest
from unittest import mock

from iotsec import keys
from iotsec.core import install_ctrl_c


class SignalTestCase(unittest.TestCase):
    def setUp(self):
        self.original = signal.getsignal(signal.SIGINT)
        install_ctrl_c()

    def tearDown(self):
        signal.signal(signal.SIGINT, self.original)


class TerminalTestCase(SignalTestCase):
    def setUp(self):
        super().setUp()
        self.master, self.slave = pty.openpty()

    def tearDown(self):
        os.close(self.master)
        os.close(self.slave)
        super().tearDown()


class ReaderTest(TerminalTestCase):
    def test_a_lone_escape_cancels_the_wait(self):
        with self.assertRaises(KeyboardInterrupt):
            with keys.cancel_on_escape(fd=self.slave):
                os.write(self.master, b"\x1b")
                for _ in range(200):
                    time.sleep(0.01)
                self.fail("Esc did not cancel")

    def test_an_arrow_key_is_not_a_press_of_escape(self):
        with keys.cancel_on_escape(fd=self.slave):
            os.write(self.master, b"\x1b[A")
            time.sleep(0.3)
            self.assertTrue(keys.swallowing_ctrl_c(),
                            "an arrow key was read as Esc")

    def test_other_keys_are_swallowed_without_cancelling(self):
        with keys.cancel_on_escape(fd=self.slave):
            os.write(self.master, b"hello")
            time.sleep(0.2)
            self.assertTrue(keys.swallowing_ctrl_c())

    def test_the_terminal_is_put_back_as_it_was_found(self):
        before = termios.tcgetattr(self.slave)
        with keys.cancel_on_escape(fd=self.slave):
            self.assertNotEqual(termios.tcgetattr(self.slave), before,
                                "the wait did not put the terminal in cbreak")
        self.assertEqual(termios.tcgetattr(self.slave), before)

    def test_the_reading_stops_with_the_wait(self):
        with keys.cancel_on_escape(fd=self.slave):
            pass
        os.write(self.master, b"x\n")
        time.sleep(0.1)
        self.assertTrue(select.select([self.slave], [], [], 0.2)[0],
                        "something is still reading the terminal")
        os.read(self.slave, 8)


class PolicyTest(TerminalTestCase):
    def test_ctrl_c_is_dropped_while_a_wait_is_open(self):
        with keys.cancel_on_escape(fd=self.slave):
            os.kill(os.getpid(), signal.SIGINT)
            self.assertTrue(keys.swallowing_ctrl_c())

    def test_the_signal_cancels_once_escape_has_asked_for_it(self):
        with self.assertRaises(KeyboardInterrupt):
            with keys.cancel_on_escape(fd=self.slave):
                keys.request_cancel()
                time.sleep(0.1)
                self.fail("the cancel never arrived")

    def test_ctrl_c_keeps_its_meaning_after_the_wait(self):
        with keys.cancel_on_escape(fd=self.slave):
            pass
        self.assertFalse(keys.swallowing_ctrl_c())
        with self.assertRaises(KeyboardInterrupt):
            os.kill(os.getpid(), signal.SIGINT)


class NoTerminalTest(SignalTestCase):
    def test_a_pipe_opens_nothing_and_keeps_ctrl_c(self):
        read_fd, write_fd = os.pipe()
        try:
            with keys.cancel_on_escape(fd=read_fd):
                self.assertFalse(keys.swallowing_ctrl_c())
                os.write(write_fd, b"\x1b")
                time.sleep(0.1)
                with self.assertRaises(KeyboardInterrupt):
                    os.kill(os.getpid(), signal.SIGINT)
        finally:
            os.close(read_fd)
            os.close(write_fd)

    def test_no_standard_input_is_not_a_terminal(self):
        self.assertFalse(keys._is_terminal(None))

    def test_the_signals_are_handled_without_a_standard_input(self):
        with mock.patch.object(keys.sys, "stdin", io.StringIO()):
            with keys.cancel_on_escape():
                self.assertFalse(keys.swallowing_ctrl_c())


class PromptBindingTest(unittest.TestCase):
    def setUp(self):
        try:
            from prompt_toolkit import PromptSession
        except ImportError:
            self.skipTest("prompt_toolkit is not installed on this machine")

    def test_escape_leaves_the_prompt_the_way_ctrl_c_does(self):
        from prompt_toolkit import PromptSession
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput

        with create_pipe_input() as pipe:
            prompt = PromptSession(input=pipe, output=DummyOutput(),
                                   key_bindings=keys.prompt_bindings())
            pipe.send_text("\x1b")
            with self.assertRaises(KeyboardInterrupt):
                with watchdog(3, "Esc never reached the binding"):
                    prompt.prompt()

    def test_the_bindings_are_only_the_one_key(self):
        from prompt_toolkit.keys import Keys

        bindings = keys.prompt_bindings().bindings
        self.assertEqual([binding.keys for binding in bindings],
                         [(Keys.Escape,)])


@contextlib.contextmanager
def watchdog(seconds, message):
    def fire(signum, frame):
        raise AssertionError(message)

    previous = signal.signal(signal.SIGALRM, fire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


if __name__ == "__main__":
    unittest.main()
