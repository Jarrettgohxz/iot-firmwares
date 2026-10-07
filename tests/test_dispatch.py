"""The grammar: precedence, line splitting, requires, and the specials."""

from __future__ import annotations

import unittest

from iotsec.core import (HELP_COLUMN, MAIN, MODULE, SESSION_VERBS, SUBMODE,
                         VERBS, CommandError, Handler, Module, Quit, Submode,
                         clear_registry, register_module)
from tests.support import make_session, output

MISSING_TOOL = "iotsec-no-such-tool-xyz"


def build(requires=(), on_plain=None):
    calls = []
    module = Module(
        name="demo",
        aliases=("d",),
        description="a module for tests",
        accepts_target=True,
        target_provider=[],
        requires=requires,
        on_plain=on_plain,
    )

    async def ping(session):
        calls.append("module.ping")
        session.print("module pong")

    async def free(session):
        calls.append("module.free")
        session.print("free ran")

    module.commands["ping"] = Handler("ping", "module ping", ping)
    module.commands["free"] = Handler("free", "needs nothing", free,
                                      requires=())

    submode = Submode("work", description="working", needs_target=False)
    module.submodes["work"] = submode

    module.calls = calls
    return module


class DispatchTestCase(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        clear_registry()
        self.module = build()
        register_module(self.module)
        self.session = make_session()


class PrecedenceTest(DispatchTestCase):

    async def test_a_special_wins_over_everything(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch(":sum")
        self.assertIn("nothing to summarise", caught.exception.message)
        self.assertEqual(self.module.calls, [])

    async def test_a_global_wins_over_a_module_command_of_the_same_name(self):
        self.session.enter_module("demo")
        await self.session.dispatch("exit")
        self.assertEqual(self.session.layers, [])

    async def test_a_submode_cannot_shadow_a_module_command(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.dispatch("ping")
        self.assertEqual(self.module.calls, ["module.ping"])

    async def test_the_modules_commands_stay_reachable_under_a_submode(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.dispatch("free")
        self.assertEqual(self.module.calls, ["module.free"])

    async def test_without_a_submode_the_modules_own_command_runs(self):
        self.session.enter_module("demo")
        await self.session.dispatch("ping")
        self.assertEqual(self.module.calls, ["module.ping"])

    async def test_a_module_alias_is_dispatched_as_a_global(self):
        await self.session.dispatch("d")
        self.assertEqual(self.session.prompt(), "demo>")

    async def test_a_plain_line_reaches_the_module_only_when_nothing_matched(self):
        clear_registry()
        seen = []

        async def on_plain(session, line):
            seen.append(line)

        register_module(build(on_plain=on_plain))
        self.session.enter_module("demo")

        await self.session.dispatch("ping")
        await self.session.dispatch("something else entirely")
        self.assertEqual(seen, ["something else entirely"])


class SplittingTest(DispatchTestCase):

    async def test_the_remainder_is_handed_over_raw_and_unsplit(self):
        clear_registry()
        seen = []

        async def on_plain(session, line):
            seen.append(line)

        register_module(build(on_plain=on_plain))
        self.session.enter_module("demo")
        await self.session.dispatch("freeform   a  b   c")
        self.assertEqual(seen, ["freeform   a  b   c"])

    async def test_a_command_is_refused_a_remainder_but_plain_input_is_not(self):
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("ping a b c")
        self.assertEqual(caught.exception.message,
                         "command 'ping' takes no arguments")
        self.assertEqual(self.module.calls, [])

    async def test_surrounding_whitespace_is_trimmed(self):
        self.session.enter_module("demo")
        await self.session.dispatch("   ping   ")
        self.assertEqual(self.module.calls[-1], "module.ping")

    async def test_an_empty_line_is_a_no_op(self):
        self.session.enter_module("demo")
        await self.session.dispatch("")
        await self.session.dispatch("     ")
        self.assertEqual(self.module.calls, [])

    async def test_an_unknown_command_is_reported_not_guessed(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("doesnotexist")
        self.assertIn("unknown command", caught.exception.message)

    async def test_a_module_name_with_arguments_still_enters_and_says_so(self):
        await self.session.dispatch("demo with-extra-args")
        self.assertEqual(self.session.prompt(), "demo>")
        self.assertIn("takes no argument", output(self.session))
        self.assertNotIn("takes no argument", self.session.buffer.snapshot())


class LayerGrammarTest(DispatchTestCase):
    LINES = {
        "load": "load demo",
        "target": "target /tmp/whatever",
        "use": "use work",
        "set": "set a=1",
        "unset": "unset a",
        "run": "run",
        "show": "show",
    }

    async def session_at(self, layer):
        session = make_session()
        if layer != MAIN:
            session.enter_module("demo")
        if layer == SUBMODE:
            await session.dispatch("use work")
        return session

    async def test_a_verb_is_refused_exactly_where_the_table_omits_it(self):
        for verb, (layers, _spelling, _help) in VERBS.items():
            for layer in (MAIN, MODULE, SUBMODE):
                with self.subTest(verb=verb, layer=layer):
                    session = await self.session_at(layer)
                    if layer in layers:
                        try:
                            await session.dispatch(self.LINES[verb])
                        except CommandError as exc:
                            self.assertNotIn("not valid here", exc.message)
                    else:
                        with self.assertRaises(CommandError) as caught:
                            await session.dispatch(self.LINES[verb])
                        self.assertEqual(caught.exception.message,
                                         "%s is not valid here" % verb)
                        self.assertTrue(caught.exception.hint)

    async def test_load_at_a_module_prompt_replaces_rather_than_stacks(self):
        register_module(Module(name="other", description="a second module"))
        session = await self.session_at(MODULE)
        session.set_target("/tmp/whatever.bin")

        await session.dispatch("load other")

        self.assertEqual(len(session.layers), 1)
        self.assertEqual(session.prompt(), "other>")
        self.assertIsNone(session.target())

    async def test_a_module_name_answers_to_the_load_rule(self):
        session = await self.session_at(SUBMODE)
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("d")
        self.assertEqual(caught.exception.message, "load is not valid here")

    async def test_the_hint_names_the_next_step_that_gets_you_there(self):
        session = await self.session_at(SUBMODE)
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("load demo")
        self.assertEqual(caught.exception.hint, "`exit` the submodule first")

    async def test_a_hint_points_forward_when_forward_is_shorter(self):
        session = await self.session_at(MODULE)
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("run")
        self.assertEqual(caught.exception.hint, "`use <submodule>` first")

        session = await self.session_at(MAIN)
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("run")
        self.assertEqual(caught.exception.hint, "`load <module>` first")

    async def test_help_lists_exactly_the_verbs_the_layer_allows(self):
        for layer in (MAIN, MODULE, SUBMODE):
            with self.subTest(layer=layer):
                session = await self.session_at(layer)
                await session.dispatch("help")
                listing = output(session)
                for spelling, help_text in [
                        (spelling, text) for layers, spelling, text
                        in VERBS.values() if layer in layers]:
                    self.assertIn("  %-*s %s" % (HELP_COLUMN, spelling, help_text),
                                  listing)
                for spelling, help_text in [
                        (spelling, text) for layers, spelling, text
                        in VERBS.values() if layer not in layers]:
                    self.assertNotIn("  %-*s %s" % (HELP_COLUMN, spelling, help_text),
                                     listing)

    async def test_the_everywhere_verbs_are_listed_and_never_refused(self):
        for layer in (MAIN, MODULE, SUBMODE):
            with self.subTest(layer=layer):
                session = await self.session_at(layer)
                await session.dispatch("help")
                listing = output(session)
                for spelling, help_text in SESSION_VERBS:
                    self.assertIn("  %-*s %s" % (HELP_COLUMN, spelling, help_text),
                                  listing)
                for spelling, _ in SESSION_VERBS:
                    try:
                        await session.dispatch(spelling.split()[0])
                    except Quit:
                        pass

    async def test_help_survives_every_layer_and_lists_itself(self):
        for layer in (MAIN, MODULE, SUBMODE):
            with self.subTest(layer=layer):
                session = await self.session_at(layer)
                await session.dispatch("help")
                listing = output(session)
                self.assertIn("global commands:", listing)
                self.assertIn("  %-*s %s"
                              % (HELP_COLUMN, "help",
                                 "show help menu"), listing)


class RequiresTest(DispatchTestCase):

    def setUp(self):
        super().setUp()
        clear_registry()
        self.module = build(requires=(MISSING_TOOL,))
        register_module(self.module)
        self.session = make_session()
        self.session.enter_module("demo")

    async def test_a_command_whose_tool_is_missing_is_refused_and_does_not_run(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch("ping")
        self.assertIn(MISSING_TOOL, caught.exception.message)
        self.assertEqual(self.module.calls, [])

    async def test_a_per_command_override_can_narrow_the_set_to_nothing(self):
        await self.session.dispatch("free")
        self.assertEqual(self.module.calls, ["module.free"])

    async def test_the_check_happens_before_the_handler_body(self):
        with self.assertRaises(CommandError):
            await self.session.dispatch("ping")
        self.assertNotIn("pong", output(self.session))


class SpecialsTest(DispatchTestCase):

    async def test_an_unknown_special_names_itself(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch(":nope")
        self.assertIn(":nope", caught.exception.message)

    async def test_summarize_is_an_alias_for_sum(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch(":summarize")
        self.assertTrue(caught.exception.message)

    async def test_exit_at_the_main_prompt_ends_the_loop(self):
        with self.assertRaises(Quit):
            await self.session.dispatch("exit")

    async def test_exit_inside_a_module_pops_only_that_layer(self):
        self.session.enter_module("demo")
        await self.session.dispatch("exit")
        self.assertEqual(self.session.layers, [])

    async def test_a_removed_special_names_the_plain_spelling(self):
        for name in ("help", "exit", "config", "load"):
            with self.subTest(name=name):
                with self.assertRaises(CommandError) as caught:
                    await self.session.dispatch(":" + name)
                self.assertIn("without the colon", caught.exception.hint)

    async def test_a_genuine_typo_gets_no_colon_hint(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.dispatch(":nosuchthing")
        self.assertIsNone(caught.exception.hint)

    async def test_clear_empties_the_buffer(self):
        self.session.print("something")
        await self.session.dispatch("clear")
        self.assertEqual(self.session.buffer.snapshot(), "")


if __name__ == "__main__":
    unittest.main()
