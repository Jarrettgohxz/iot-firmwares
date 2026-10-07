"""The lazy target menu, and the REPL loop around it."""

from __future__ import annotations

import shutil
import tempfile
import unittest

from iotsec.core import CommandError, Module, clear_registry, register_module
from iotsec.modules._common import file_targets
from tests.support import make_session, output

OPTIONS = ["/images/one.bin", "/images/two.bin"]


def build(options=tuple(OPTIONS), provider=None):
    module = Module(
        name="demo",
        description="a module for tests",
        accepts_target=True,
        target_provider=provider if provider is not None else list(options),
    )

    @module.command("ping", help="say pong")
    async def cmd_ping(session):
        session.print("pong")

    @module.command("needs", help="needs a target")
    async def cmd_needs(session):
        target = await session.require_target()
        session.print("using %s" % target)

    return module


class MenuTestCase(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        clear_registry()
        self.module = build()
        register_module(self.module)


class LazinessTest(MenuTestCase):

    async def test_entering_a_module_opens_no_menu(self):
        session = make_session()
        await session.dispatch("load demo")
        self.assertEqual(session.prompt(), "demo>")
        self.assertNotIn("choose a target", output(session))
        self.assertEqual(len(session.layers), 1)

    async def test_a_command_that_needs_no_target_never_waits_for_one(self):
        session = make_session()
        await session.dispatch("load demo")
        await session.dispatch("ping")
        self.assertIn("pong", output(session))
        self.assertEqual(len(session.layers), 1)

    async def test_the_menu_opens_at_the_moment_the_answer_is_needed(self):
        session = make_session(inputs=["1"])
        await session.dispatch("load demo")
        self.assertNotIn("choose a target", output(session))

        await session.dispatch("needs")
        self.assertIn("choose a target", output(session))
        self.assertIn("using /images/one.bin", output(session))


class MenuTest(MenuTestCase):

    async def test_the_menu_is_chrome_and_never_enters_the_buffer(self):
        session = make_session(inputs=["1"])
        session.enter_module("demo")
        await session.choose_target()
        self.assertIn("1) /images/one.bin", output(session))
        self.assertNotIn("choose a target", session.buffer.snapshot())
        self.assertNotIn("1) /images/one.bin", session.buffer.snapshot())

    async def test_a_selection_sets_the_target_without_touching_the_stack(self):
        session = make_session(inputs=["2"])
        session.enter_module("demo")
        chosen = await session.choose_target()
        self.assertEqual(chosen, "/images/two.bin")
        self.assertEqual(session.target(), "/images/two.bin")
        self.assertEqual(session.prompt(), "demo>")
        self.assertEqual(len(session.layers), 1)

    async def test_an_existing_target_is_returned_without_a_menu(self):
        session = make_session()
        session.enter_module("demo")
        session.set_target("/images/one.bin")
        self.assertEqual(await session.require_target(), "/images/one.bin")
        self.assertNotIn("choose a target", output(session))

    async def test_cancelling_leaves_the_state_untouched(self):
        session = make_session(inputs=[""])
        session.enter_module("demo")
        before = list(session.layers)
        with self.assertRaises(CommandError):
            await session.choose_target()
        self.assertEqual(session.layers, before)
        self.assertIsNone(session.target())

    async def test_eof_cancels_rather_than_hanging(self):
        session = make_session(inputs=[])
        session.enter_module("demo")
        with self.assertRaises(CommandError):
            await session.choose_target()
        self.assertIsNone(session.target())

    async def test_something_that_is_not_a_number_is_refused(self):
        session = make_session(inputs=["two"])
        session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await session.choose_target()
        self.assertIn("not a number", caught.exception.message)
        self.assertIsNone(session.target())

    async def test_a_number_outside_the_list_is_refused(self):
        session = make_session(inputs=["7"])
        session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await session.choose_target()
        self.assertIn("choose 1 to 2", caught.exception.message)

    async def test_a_command_that_cannot_get_a_target_does_not_run(self):
        session = make_session(inputs=[""])
        session.enter_module("demo")
        await self.assertRaisesAsync(CommandError, session.dispatch, "needs")
        self.assertNotIn("using", output(session))

    async def assertRaisesAsync(self, exc, coro_fn, *args):
        with self.assertRaises(exc):
            await coro_fn(*args)


class EmptyProviderTest(unittest.IsolatedAsyncioTestCase):

    async def test_no_options_is_reported_rather_than_an_empty_menu(self):
        clear_registry()
        register_module(build(options=()))
        session = make_session()
        session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await session.choose_target()
        self.assertIn("no targets available", caught.exception.message)


class EmptyFileMenuTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)

    async def message_from(self, provider):
        register_module(build(provider=provider))
        session = make_session()
        session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await session.choose_target()
        return caught.exception

    async def test_the_directory_is_named_so_you_know_where_to_put_a_file(self):
        error = await self.message_from(file_targets(self.directory, (".bin",)))
        self.assertIn(self.directory, error.message)
        self.assertNotIn("no targets available", error.message)

    async def test_the_suffixes_become_a_hint_saying_what_it_accepts(self):
        error = await self.message_from(
            file_targets(self.directory, (".bin", ".elf")))
        self.assertIn(".bin", error.hint)
        self.assertIn(".elf", error.hint)

    async def test_a_provider_with_no_suffixes_is_not_asked_to_list_any(self):
        error = await self.message_from(file_targets(self.directory))
        self.assertIn(self.directory, error.message)
        self.assertNotIn(".", error.hint)

    async def test_an_unlabelled_callable_keeps_the_generic_message(self):
        error = await self.message_from(lambda: [])
        self.assertIn("no targets available", error.message)


class ProviderTest(unittest.IsolatedAsyncioTestCase):

    async def test_a_callable_provider_is_evaluated_each_time_it_opens(self):
        available = ["/images/one.bin"]
        clear_registry()
        register_module(build(provider=lambda: list(available)))

        first = make_session(inputs=["1"])
        first.enter_module("demo")
        self.assertEqual(await first.choose_target(), "/images/one.bin")

        available.append("/images/two.bin")

        second = make_session(inputs=["2"])
        second.enter_module("demo")
        self.assertEqual(await second.choose_target(), "/images/two.bin")


class LoopTest(MenuTestCase):

    async def test_the_loop_dispatches_until_eof(self):
        session = make_session(inputs=["load demo", "ping", "exit", "ping"])
        await session.run()
        self.assertEqual(output(session).count("pong"), 1)

    async def test_submitted_input_is_recorded_without_being_printed_again(self):
        session = make_session(inputs=["load demo", "ping", "exit"])
        await session.run()
        snapshot = session.buffer.snapshot()
        self.assertIn("> ping", snapshot)
        self.assertIn("pong", snapshot)
        self.assertEqual(output(session).count("> ping"), 0)

    async def test_an_error_is_reported_and_the_loop_continues(self):
        session = make_session(inputs=["nonsense", "load demo", "ping", "exit"])
        await session.run()
        self.assertIn("unknown command", output(session))
        self.assertIn("pong", output(session))

    async def test_a_blank_line_is_not_recorded_and_not_dispatched(self):
        session = make_session(inputs=["", "   ", "load demo", "exit"])
        await session.run()
        self.assertEqual(session.buffer.snapshot(), "> load demo\n> exit")
        self.assertEqual(session.prompt(), "iotsec.tools>")

    async def test_eof_ends_the_loop_without_an_error(self):
        session = make_session(inputs=[])
        await session.run()
        self.assertEqual(session.layers, [])


if __name__ == "__main__":
    unittest.main()
