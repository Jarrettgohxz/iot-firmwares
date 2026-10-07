"""The shipped modules: what each declares, and the seams left for later."""

from __future__ import annotations

import unittest

from iotsec.console import GRAY
from iotsec.core import (GLOBALS, CommandError, Module, Stub, clear_registry,
                         register_module, resolve_module, tool_available)
from iotsec.modules._common import require_file
from tests.support import fresh_registry, make_session, output

RULE = "─"

MISSING = "iotsec-no-such-tool-xyz"


class ShapeTest(unittest.TestCase):

    def setUp(self):
        self.mods = fresh_registry()

    def test_firmware_is_reachable_by_its_short_name(self):
        self.assertIs(resolve_module("fw"), self.mods["firmware"])
        self.assertEqual(self.mods["firmware"].prompt_name, "firmware")

    def test_firmware_owns_its_target_rule_and_declares_its_tool(self):
        firmware = self.mods["firmware"]
        self.assertTrue(firmware.accepts_target)
        self.assertIs(firmware.validate_target, require_file)
        self.assertEqual(firmware.requires, ("binwalk",))

    def test_firmwares_emulation_submode_can_start_and_stop_its_own_work(self):
        submode = self.mods["firmware"].submodes["emulation"]
        self.assertIsNotNone(submode.on_exit)
        self.assertIsNotNone(submode.on_run)
        self.assertFalse(hasattr(submode, "commands"))

    def test_firmwares_emulation_submode_declares_its_arguments(self):
        submode = self.mods["firmware"].submodes["emulation"]
        self.assertEqual(sorted(submode.arguments), ["mode"])
        self.assertIsNone(submode.arguments["mode"].default)

    def test_the_emulation_submode_does_not_inherit_binwalk(self):
        firmware = self.mods["firmware"]
        self.assertEqual(firmware.submodes["emulation"].requires, ())
        self.assertEqual(firmware.requires, ("binwalk",))

    def test_a_placeholder_inherits_the_modules_tools(self):
        firmware = self.mods["firmware"]
        self.assertEqual(firmware.commands["unpack"].requires, None)
        self.assertEqual(firmware.requires, ("binwalk",))

    def test_binary_takes_a_target_but_declares_no_external_tool(self):
        binary = self.mods["binary"]
        self.assertTrue(binary.accepts_target)
        self.assertEqual(binary.requires, ())

    def test_labs_targets_are_ids_so_it_uses_its_own_validator(self):
        labs = self.mods["labs"]
        self.assertTrue(labs.accepts_target)
        self.assertIsNot(labs.validate_target, require_file)
        self.assertEqual(labs.validate_target("ex-sqlite-bypass"),
                         "ex-sqlite-bypass")

    def test_labs_refuses_what_is_not_an_id(self):
        with self.assertRaises(CommandError):
            self.mods["labs"].validate_target("not a valid id!")

    def test_a_path_is_not_an_exercise_id(self):
        with self.assertRaises(CommandError):
            self.mods["labs"].validate_target("/tmp/image.bin")

    def test_the_shell_module_is_all_plain_input(self):
        shell = self.mods["shell"]
        self.assertEqual(shell.commands, {})
        self.assertIsNotNone(shell.on_plain)
        self.assertFalse(shell.accepts_target)

    def test_chat_reaches_the_model_through_plain_input(self):
        chat = self.mods["chat"]
        self.assertIsNotNone(chat.on_plain)
        self.assertIn("history", chat.commands)
        self.assertIn("reset", chat.commands)

    def test_only_chat_keeps_real_commands(self):
        for name, module in self.mods.items():
            if name == "shell":
                expected = []
            elif name == "chat":
                expected = ["history", "reset"]
            elif name == "firmware":
                expected = ["unpack"]
            else:
                expected = ["example"]
            self.assertEqual(sorted(module.commands), expected, name)

    def test_no_shipped_module_claims_a_global_name(self):
        for name, module in self.mods.items():
            for command in module.commands:
                self.assertNotIn(command, GLOBALS,
                                 "%s.%s shadows a global" % (name, command))


class RequireFileTest(unittest.TestCase):

    def test_a_missing_path_says_so(self):
        with self.assertRaises(CommandError) as caught:
            require_file("/no/such/file/anywhere.bin")
        self.assertEqual(caught.exception.message,
                         "target not found: /no/such/file/anywhere.bin")

    def test_a_directory_is_not_a_file(self):
        with self.assertRaises(CommandError) as caught:
            require_file("/tmp")
        self.assertIn("must be a file", caught.exception.message)

    def test_a_real_file_passes_and_is_returned(self):
        self.assertEqual(require_file(__file__), __file__)


class RequiresAnnotationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()
        module = Module(name="demo", description="tests", requires=(MISSING,))

        @module.command("inherits", help="uses the module's tools")
        async def cmd_inherits(session):
            pass

        @module.command("overrides", help="needs nothing", requires=())
        async def cmd_overrides(session):
            pass

        register_module(module)
        self.session = make_session()
        self.session.enter_module("demo")

    async def test_a_missing_tool_is_named_in_the_listing(self):
        await self.session.dispatch("help")
        self.assertIn("(missing: %s)" % MISSING, output(self.session))

    async def test_a_command_that_overrides_the_set_is_not_annotated(self):
        await self.session.dispatch("help")
        lines = [line for line in output(self.session).splitlines()
                 if line.strip().startswith("overrides")]
        self.assertEqual(len(lines), 1)
        self.assertNotIn("missing", lines[0])


class PromptFrameTest(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        fresh_registry()

    def session(self, name="chat", terminal=True, inputs=("hi",)):
        session = make_session(inputs=list(inputs), terminal=terminal)
        session.enter_module(name)
        return session

    def drawn(self, session):
        rule = session.console.paint(session.frame(), GRAY)
        return [line for line in output(session).splitlines() if line == rule]

    async def test_the_chat_prompt_is_drawn_between_two_rules(self):
        session = self.session()
        self.assertEqual(await session.read_line(session.prompt()), "hi")
        self.assertEqual(len(self.drawn(session)), 2)

    async def test_the_rule_spans_the_terminal_it_is_drawn_on(self):
        session = self.session()
        self.assertEqual(len(session.frame()), session.console.width - 1)

    async def test_a_module_that_asks_for_no_rule_gets_none(self):
        session = self.session(name="firmware")
        self.assertEqual(session.frame(), "")
        await session.read_line(session.prompt())
        self.assertEqual(self.drawn(session), [])

    async def test_the_rule_is_never_drawn_over_a_pipe(self):
        session = self.session(terminal=False)
        await session.read_line(session.prompt())
        self.assertNotIn(RULE, output(session))

    async def test_the_rule_stays_out_of_the_buffer_that_sum_reads(self):
        session = self.session()
        await session.read_line(session.prompt())
        self.assertNotIn(RULE, session.buffer.snapshot())

    async def test_the_prompt_itself_is_still_one_line_of_its_own(self):
        session = self.session()
        self.assertEqual(session.prompt(), "chat>")


class FirmwareSeamTest(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        fresh_registry()
        self.session = make_session()
        self.session.enter_module("fw")
        self.session.set_target(__file__)

    async def test_the_prompt_names_the_module_not_the_file(self):
        self.assertEqual(self.session.prompt(), "firmware>")
        self.assertEqual(self.session.target(), __file__)

    async def test_a_command_reports_itself_before_doing_its_slow_work(self):
        with self.assertRaises(Stub):
            await self.session.dispatch("unpack")
        self.assertIn("running unpack ...", output(self.session))
        self.assertIn("running unpack ...", self.session.buffer.snapshot())

    async def test_the_stub_says_the_work_is_not_written(self):
        with self.assertRaises(Stub) as caught:
            await self.session.dispatch("unpack")
        self.assertIn("not implemented yet", caught.exception.message)

    @unittest.skipIf(tool_available("binwalk"), "binwalk is installed here")
    async def test_the_placeholder_is_refused_when_the_modules_tool_is_absent(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("unpack")
        self.assertIn("binwalk", caught.exception.message)
        self.assertNotIn("running unpack", output(self.session))

    @unittest.skipUnless(tool_available("binwalk"), "binwalk is not installed here")
    async def test_the_placeholder_reaches_its_stub_when_the_tool_is_present(self):
        with self.assertRaises(Stub):
            await self.session.dispatch("unpack")
        self.assertIn("running unpack ...", output(self.session))

    async def test_entering_emulation_does_not_start_it(self):
        await self.session.dispatch("use emulation")
        self.assertEqual(self.session.prompt(), "firmware:emulation>")
        self.assertNotIn("running emulation", output(self.session))

    async def test_a_failed_emulation_never_reports_itself_as_running(self):
        await self.session.dispatch("use emulation")
        with self.assertRaises(Stub):
            await self.session.dispatch("run")
        self.assertIn("running emulation ...", output(self.session))
        self.assertEqual(self.session.running, set())

    async def test_the_submode_arguments_reach_the_start(self):
        await self.session.dispatch("use emulation")
        await self.session.dispatch("set mode=debug")
        with self.assertRaises(Stub) as caught:
            await self.session.dispatch("run")
        self.assertIn("mode=debug", caught.exception.message)

    async def test_the_emulation_arguments_die_with_the_submode(self):
        await self.session.dispatch("use emulation")
        await self.session.dispatch("set mode=debug")
        await self.session.dispatch("exit")
        await self.session.dispatch("use emulation")
        self.assertEqual(self.session.arguments(), {})

    async def test_an_unfamiliar_command_falls_through_to_plain_input(self):
        with self.assertRaises(CommandError):
            await self.session.dispatch("frobnicate")

    async def test_a_command_refuses_inline_arguments(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("unpack extra --opts")
        self.assertEqual(caught.exception.message,
                         "command 'unpack' takes no arguments")
        self.assertTrue(caught.exception.hint)
        self.assertNotIn("running unpack", output(self.session))

    async def test_the_modules_command_still_runs_from_inside_the_submode(self):
        await self.session.dispatch("use emulation")
        with self.assertRaises(Stub) as caught:
            await self.session.dispatch("unpack")
        self.assertIn("not implemented yet", caught.exception.message)


class ChatCommandsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        fresh_registry()
        self.session = make_session()
        self.session.enter_module("chat")

    async def test_history_says_so_rather_than_printing_nothing(self):
        await self.session.dispatch("history")
        self.assertIn("transcript is empty", output(self.session))

    async def test_history_prints_the_turns(self):
        self.session.transcript.extend([
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ])
        await self.session.dispatch("history")
        listing = output(self.session)
        self.assertIn("user: hello", listing)
        self.assertIn("assistant: hi", listing)

    async def test_reset_clears_the_transcript_and_says_how_much_went(self):
        self.session.transcript.extend([
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ])
        await self.session.dispatch("reset")
        self.assertEqual(self.session.transcript, [])
        self.assertIn("transcript cleared (2 turns)", output(self.session))

    async def test_being_real_does_not_exempt_them_from_the_argument_rule(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("reset everything")
        self.assertEqual(caught.exception.message,
                         "command 'reset' takes no arguments")


class LoadListingTest(unittest.IsolatedAsyncioTestCase):

    async def test_load_with_no_argument_lists_the_modules(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load")
        listing = output(session)
        for name in ("firmware", "chat", "shell", "labs"):
            self.assertIn(name, listing)
        self.assertIn("[fw]", listing)
        self.assertIn("firmware tools", listing)

    async def test_the_listing_ends_with_an_example_of_the_verb(self):
        modules = fresh_registry()
        session = make_session()
        await session.dispatch("load")
        self.assertIn("eg. `load %s`" % next(iter(modules)), output(session))

    async def test_the_listing_is_chrome(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load")
        self.assertEqual(session.buffer.snapshot(), "")


class UseListingTest(unittest.IsolatedAsyncioTestCase):

    async def test_use_with_no_argument_lists_the_submodules(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load fw")
        await session.dispatch("use")
        listing = output(session)
        self.assertIn("submodules:", listing)
        self.assertIn("emulation", listing)
        self.assertIn("run firmware emulation", listing)

    async def test_the_listing_ends_with_an_example_of_the_verb(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load fw")
        await session.dispatch("use")
        self.assertIn("eg. `use emulation`", output(session))

    async def test_the_listing_is_chrome(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load fw")
        await session.dispatch("use")
        self.assertEqual(session.buffer.snapshot(), "")

    async def test_use_outside_a_module_points_at_load(self):
        fresh_registry()
        session = make_session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("use emulation")
        self.assertEqual(caught.exception.hint, "`load <module>` first")

    async def test_a_module_with_no_submodules_says_so(self):
        fresh_registry()
        session = make_session()
        await session.dispatch("load chat")
        await session.dispatch("use")
        self.assertIn("no submodules", output(session))


if __name__ == "__main__":
    unittest.main()
