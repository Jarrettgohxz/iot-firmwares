"""Session state: the layer stack, the prompt, and every transition."""

from __future__ import annotations

import unittest

from iotsec.commands import _example_line
from iotsec.core import (MAX_LAYERS, MODULE, CommandError, Module, Submode,
                         clear_registry, register_module)
from tests.support import make_session


def demo_module(accepts_target=True, options=(), validator=None, name="demo",
                aliases=("d",), arguments=(), on_run=None, requires=(),
                needs_target=False, set_example=None, **kwargs):
    submode = Submode("work", description="working", arguments=arguments,
                      on_run=on_run, needs_target=needs_target,
                      set_example=set_example)
    module = Module(
        name=name,
        aliases=aliases,
        description="a module for tests",
        accepts_target=accepts_target,
        target_provider=list(options),
        validate_target=validator,
        requires=requires,
        submodes={"work": submode},
        **kwargs
    )

    @module.command("ping", help="say pong")
    async def cmd_ping(session):
        session.print("pong")

    return module


class StateTestCase(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        clear_registry()
        self.module = demo_module()
        register_module(self.module)
        self.session = make_session()


class PromptTest(StateTestCase):

    def test_the_main_prompt_keeps_the_tool_name(self):
        self.assertEqual(self.session.prompt(), "iotsec.tools>")

    def test_a_module_drops_the_iotsec_wrapper(self):
        self.session.enter_module("demo")
        self.assertEqual(self.session.prompt(), "demo>")

    def test_the_target_never_appears_in_the_prompt(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/some/dir/image.bin")
        self.assertEqual(self.session.prompt(), "demo>")

    async def test_a_submode_is_named_after_the_module(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/image.bin")
        await self.session.enter_submode("work")
        self.assertEqual(self.session.prompt(), "demo:work>")

    def test_the_alias_enters_the_same_module(self):
        self.session.enter_module("d")
        self.assertEqual(self.session.prompt(), "demo>")


class LayerTest(StateTestCase):

    def test_enter_module_pushes_exactly_one_layer(self):
        self.session.enter_module("demo")
        self.assertEqual(len(self.session.layers), 1)

    def test_entering_the_topmost_module_again_is_a_no_op(self):
        self.session.enter_module("demo")
        self.session.enter_module("demo")
        self.assertEqual(len(self.session.layers), 1)

    def test_a_target_is_not_a_layer_of_its_own(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/image.bin")
        self.assertEqual(len(self.session.layers), 1)

    def test_exit_removes_exactly_one_layer(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/image.bin")
        self.assertTrue(self.session.exit())
        self.assertEqual(self.session.prompt(), "iotsec.tools>")

    def test_exit_at_the_main_prompt_reports_nothing_left(self):
        self.assertFalse(self.session.exit())
        self.assertEqual(self.session.layers, [])

    def test_leaving_a_module_returns_to_what_was_underneath(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/image.bin")
        self.session.enter_module("demo")
        self.session.exit()
        self.assertEqual(self.session.prompt(), "iotsec.tools>")

    def test_the_stack_refuses_to_grow_without_bound(self):
        self.session.enter_module("demo")
        for _ in range(MAX_LAYERS):
            try:
                self.session.push(MODULE, "demo")
            except CommandError:
                break
        self.assertLessEqual(len(self.session.layers), MAX_LAYERS)


class UseValidationTest(StateTestCase):

    def test_an_unknown_module_is_refused_with_the_names_available(self):
        with self.assertRaises(CommandError) as caught:
            self.session.enter_module("nope")
        self.assertIn("unknown module", caught.exception.message)
        self.assertIn("demo", caught.exception.hint)

    def test_a_refused_module_leaves_the_stack_untouched(self):
        self.session.enter_module("demo")
        before = list(self.session.layers)
        with self.assertRaises(CommandError):
            self.session.enter_module("nope")
        self.assertEqual(self.session.layers, before)

    def test_a_module_cannot_take_a_global_name(self):
        clear_registry()
        with self.assertRaises(CommandError):
            register_module(demo_module(name="run", aliases=()))


class TargetValidationTest(StateTestCase):
    def test_a_target_without_a_module_is_refused(self):
        with self.assertRaises(CommandError) as caught:
            self.session.set_target("/tmp/x.bin")
        self.assertIn("no active module", caught.exception.message)
        self.assertEqual(caught.exception.hint, "`load <module>` first")

    def test_a_module_that_takes_no_target_refuses_one(self):
        clear_registry()
        register_module(demo_module(name="plain", accepts_target=False))
        self.session.enter_module("plain")
        with self.assertRaises(CommandError) as caught:
            self.session.set_target("/tmp/x.bin")
        self.assertIn("does not accept a target", caught.exception.message)
        self.assertIsNone(self.session.target())

    def test_an_empty_target_is_refused(self):
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            self.session.set_target("")
        self.assertIn("`target <value>`", caught.exception.message)
        self.assertIsNone(self.session.target())

    async def test_a_target_is_refused_inside_a_submode(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            self.session.set_target("/tmp/y.bin")
        self.assertIn("cannot change the target from work",
                      caught.exception.message)
        self.assertEqual(caught.exception.hint, "`exit` the submodule first")
        self.assertEqual(self.session.target(), "/tmp/x.bin")

    def test_a_module_validator_can_refuse_a_value(self):
        def only_bin(value):
            if not value.endswith(".bin"):
                raise CommandError("expected a .bin image")

        clear_registry()
        register_module(demo_module(validator=only_bin))
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            self.session.set_target("/tmp/x.img")
        self.assertIn("expected a .bin image", caught.exception.message)
        self.assertIsNone(self.session.target())

    def test_a_validator_that_accepts_anything_lets_an_id_through(self):
        def any_id(value):
            if not value.startswith("ex-"):
                raise CommandError("not an exercise id")

        clear_registry()
        register_module(demo_module(validator=any_id))
        self.session.enter_module("demo")
        self.session.set_target("ex-sqlite-auth-bypass")
        self.assertEqual(self.session.target(), "ex-sqlite-auth-bypass")

    def test_a_tilde_is_expanded_before_the_module_sees_it(self):
        seen = []

        def record(value):
            seen.append(value)

        clear_registry()
        register_module(demo_module(validator=record))
        self.session.enter_module("demo")
        self.session.set_target("~/image.bin")
        self.assertFalse(seen[0].startswith("~"))
        self.assertTrue(seen[0].endswith("/image.bin"))


class TargetLifetimeTest(StateTestCase):
    async def test_the_target_survives_a_trip_through_a_submode(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        await self.session.enter_submode("work")
        self.session.exit()
        self.assertEqual(self.session.target(), "/tmp/x.bin")

    def test_the_target_dies_with_the_module(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        self.session.exit()
        self.assertIsNone(self.session.target())

    def test_unset_drops_the_target_without_leaving_the_module(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        self.session.clear_target()
        self.assertIsNone(self.session.target())
        self.assertEqual(self.session.prompt(), "demo>")

    def test_unsetting_a_target_that_is_already_unset_is_harmless(self):
        self.session.enter_module("demo")
        self.assertIsNone(self.session.clear_target())


class ArgumentTest(StateTestCase):
    def arguments_module(self, **kwargs):
        clear_registry()
        module = demo_module(arguments=(("kernel", None, "the kernel"),
                                        ("timeout", "300", "how long")),
                             **kwargs)
        register_module(module)
        return module

    async def test_setting_an_argument_stores_it(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("kernel", "zImage")
        self.assertEqual(self.session.arguments(), {"kernel": "zImage"})

    async def test_an_undeclared_argument_is_refused_with_the_known_ones(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            self.session.set_argument("krenel", "zImage")
        self.assertIn("no argument 'krenel'", caught.exception.message)
        self.assertIn("kernel, timeout", caught.exception.hint)

    async def test_setting_target_is_answered_with_the_target_verb(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            self.session.set_argument("target", "1")
        self.assertIn("`target <value>`", caught.exception.hint)

    def test_a_submode_may_not_declare_an_argument_called_target(self):
        with self.assertRaises(CommandError):
            Submode("work", arguments=("target",))

    def test_the_reserved_name_is_refused_by_the_declarator_too(self):
        with self.assertRaises(CommandError):
            Submode("work").argument("target")

    async def test_unsetting_restores_the_declared_default(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("timeout", "60")
        had, default = self.session.unset_argument("timeout")
        self.assertTrue(had)
        self.assertEqual(default, "300")
        self.assertEqual(self.session.arguments(), {})

    async def test_an_argument_without_a_default_is_simply_gone(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("kernel", "zImage")
        had, default = self.session.unset_argument("kernel")
        self.assertTrue(had)
        self.assertIsNone(default)

    def test_setting_an_argument_outside_a_submode_is_refused(self):
        self.arguments_module()
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            self.session.set_argument("kernel", "zImage")
        self.assertEqual(caught.exception.hint, "`use <submodule>` first")

    async def test_arguments_are_dropped_when_the_submode_is_left(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("kernel", "zImage")
        self.session.exit()
        self.assertIsNone(self.session.arguments())

    async def test_each_visit_to_a_submode_starts_from_the_defaults(self):
        self.arguments_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("kernel", "zImage")
        self.session.exit()
        await self.session.enter_submode("work")
        self.assertEqual(self.session.arguments(), {})


class ExampleLineTest(unittest.TestCase):
    def test_the_prefix_is_not_part_of_the_command(self):
        self.assertEqual(_example_line("load <module>", "load chat"),
                         "  usage: `load <module>` eg. `load chat`")

    def test_the_line_carries_exactly_two_spans(self):
        self.assertEqual(_example_line("set <name>=<value>",
                                       "set mode=debug").count("`"), 4)

    def test_the_indent_stays_outside_the_colour(self):
        self.assertTrue(_example_line("use <submodule>", "use work")
                        .startswith("  usage:"))


class SetExampleTest(StateTestCase):
    async def example_hint(self, **kwargs):
        clear_registry()
        register_module(demo_module(arguments=(("kernel", None, "the kernel"),
                                               ("timeout", "300", "how long")),
                                    **kwargs))
        session = make_session()
        session.enter_module("demo")
        await session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("set kernelzimage")
        return caught.exception.hint

    async def test_a_declared_example_is_used_verbatim(self):
        self.assertEqual(await self.example_hint(set_example="set mode=debug"),
                         "an argument is set as `set mode=debug`")

    async def test_without_one_the_first_argument_names_the_shape(self):
        self.assertEqual(await self.example_hint(),
                         "an argument is set as `set kernel=<value>`")

    async def test_a_submode_with_no_arguments_shows_the_bare_shape(self):
        clear_registry()
        register_module(demo_module())
        session = make_session()
        session.enter_module("demo")
        await session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("set kernelzimage")
        self.assertEqual(caught.exception.hint,
                         "an argument is set as `set <name>=<value>`")


class SetListingTest(StateTestCase):
    DECLARED = (("kernel", None, "the kernel"), ("timeout", "300", "how long"))

    async def listing_session(self, arguments=DECLARED):
        clear_registry()
        register_module(demo_module(arguments=arguments))
        session = make_session()
        session.enter_module("demo")
        await session.enter_submode("work")
        return session

    def lines_starting(self, session, word):
        return [line for line in session.stream.getvalue().splitlines()
                if line.strip().startswith(word)]


    async def test_bare_set_lists_the_declared_arguments(self):
        session = await self.listing_session()
        await session.dispatch("set")
        listing = session.stream.getvalue()
        self.assertIn("arguments:", listing)
        self.assertIn("kernel", listing)
        self.assertIn("the kernel", listing)

    async def test_the_set_listing_ends_with_an_example_of_the_verb(self):
        session = await self.listing_session()
        await session.dispatch("set")
        self.assertIn("eg. `set kernel=<value>`", session.stream.getvalue())

    async def test_the_set_listing_is_chrome(self):
        session = await self.listing_session()
        await session.dispatch("set")
        self.assertEqual(session.buffer.snapshot(), "")

    async def test_the_listing_marks_a_declared_default(self):
        session = await self.listing_session()
        await session.dispatch("set")
        rows = self.lines_starting(session, "timeout")
        self.assertEqual(len(rows), 1)
        self.assertIn("(default: 300)", rows[0])

    async def test_the_listing_marks_an_argument_with_no_default(self):
        session = await self.listing_session()
        await session.dispatch("set")
        rows = self.lines_starting(session, "kernel")
        self.assertEqual(len(rows), 1)
        self.assertIn("(no default)", rows[0])

    async def test_the_listing_keeps_declaration_order(self):
        session = await self.listing_session()
        await session.dispatch("set")
        listing = session.stream.getvalue()
        self.assertLess(listing.index("kernel"), listing.index("timeout"))


    async def test_bare_unset_lists_the_declared_arguments(self):
        session = await self.listing_session()
        await session.dispatch("unset")
        listing = session.stream.getvalue()
        self.assertIn("arguments:", listing)
        self.assertIn("kernel", listing)

    async def test_the_unset_listing_ends_with_an_example_of_the_verb(self):
        session = await self.listing_session()
        await session.dispatch("unset")
        self.assertIn("eg. `unset kernel`", session.stream.getvalue())

    async def test_bare_unset_lists_without_clearing_anything(self):
        session = await self.listing_session()
        session.set_argument("kernel", "zImage")
        await session.dispatch("unset")
        self.assertEqual(session.arguments(), {"kernel": "zImage"})


    async def test_a_submode_with_no_arguments_says_so(self):
        session = await self.listing_session(arguments=())
        await session.dispatch("set")
        self.assertIn("work declares no arguments", session.stream.getvalue())

    async def test_an_empty_listing_carries_no_example_line(self):
        session = await self.listing_session(arguments=())
        await session.dispatch("set")
        self.assertNotIn("eg.", session.stream.getvalue())

    async def test_a_name_without_a_value_is_still_refused(self):
        session = await self.listing_session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("set kernel")
        self.assertIn("expected <name>=<value>", caught.exception.message)

    async def test_an_empty_value_still_points_at_unset(self):
        session = await self.listing_session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("set kernel=")
        self.assertEqual(caught.exception.hint, "use `unset kernel` to clear it")


class SubmodeTest(StateTestCase):

    async def test_invoking_a_submode_pushes_a_layer(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.assertEqual(len(self.session.layers), 2)

    async def test_an_unknown_submode_is_refused(self):
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await self.session.enter_submode("nope")
        self.assertIn("no submodule", caught.exception.message)
        self.assertEqual(len(self.session.layers), 1)

    async def test_reinvoking_the_topmost_submode_is_a_no_op(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.enter_submode("work")
        self.assertEqual(len(self.session.layers), 2)

    async def test_a_target_is_asked_for_before_the_layer_is_pushed(self):
        clear_registry()
        register_module(demo_module(options=["/images/one.bin"],
                                    needs_target=True))
        self.session = make_session(inputs=["1"])
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.assertEqual(self.session.target(), "/images/one.bin")
        self.assertEqual(self.session.prompt(), "demo:work>")

    async def test_a_submode_that_needs_no_target_opens_no_menu(self):
        clear_registry()
        register_module(demo_module(options=[]))
        self.session = make_session()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.assertEqual(self.session.prompt(), "demo:work>")

    async def test_a_cancelled_menu_does_not_enter_the_submode(self):
        clear_registry()
        register_module(demo_module(options=["/images/one.bin"],
                                    needs_target=True))
        self.session = make_session(inputs=[""])
        self.session.enter_module("demo")
        with self.assertRaises(CommandError):
            await self.session.enter_submode("work")
        self.assertEqual(len(self.session.layers), 1)

    async def test_exit_runs_on_exit_so_a_bare_exit_stops_the_work(self):
        stops = []
        clear_registry()
        module = demo_module()
        module.submodes["work"].on_exit = lambda session: stops.append(True)
        register_module(module)

        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.exit()
        self.assertEqual(stops, [True])

    async def test_on_exit_is_not_run_when_the_layer_popped_is_not_that_submode(self):
        stops = []
        clear_registry()
        module = demo_module()
        module.submodes["work"].on_exit = lambda session: stops.append(True)
        register_module(module)

        self.session.enter_module("demo")
        self.session.exit()
        self.assertEqual(stops, [])


class RunTest(StateTestCase):
    def running_module(self, **kwargs):
        started = []

        async def on_run(session, values):
            started.append(values)
            return "handle"

        clear_registry()
        register_module(demo_module(on_run=on_run, **kwargs))
        self.session = make_session()
        return started

    async def test_run_hands_over_the_values_with_defaults_filled_in(self):
        started = self.running_module(
            arguments=(("kernel", None, ""), ("timeout", "300", "")))
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("kernel", "zImage")
        await self.session.run_submode()
        self.assertEqual(started, [{"kernel": "zImage", "timeout": "300"}])

    async def test_the_handle_is_kept_for_on_exit_to_stop(self):
        self.running_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.run_submode()
        self.assertEqual(self.session.work["work"], "handle")

    async def test_running_twice_is_refused_rather_than_started_twice(self):
        self.running_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.run_submode()
        with self.assertRaises(CommandError) as caught:
            await self.session.run_submode()
        self.assertIn("already running", caught.exception.message)

    async def test_exiting_clears_the_running_mark_so_it_can_start_again(self):
        self.running_module()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.run_submode()
        self.session.exit()
        self.assertEqual(self.session.running, set())

    async def test_a_start_that_raised_leaves_nothing_marked_running(self):
        async def on_run(session, values):
            raise CommandError("it would not boot")

        clear_registry()
        register_module(demo_module(on_run=on_run))
        self.session = make_session()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError):
            await self.session.run_submode()
        self.assertEqual(self.session.running, set())
        self.assertEqual(self.session.work, {})

    async def test_run_without_a_module_names_load(self):
        with self.assertRaises(CommandError) as caught:
            await self.session.run_submode()
        self.assertEqual(caught.exception.hint, "`load <module>` first")

    async def test_run_without_a_submode_names_use(self):
        self.running_module()
        self.session.enter_module("demo")
        with self.assertRaises(CommandError) as caught:
            await self.session.run_submode()
        self.assertEqual(caught.exception.hint, "`use <submodule>` first")

    async def test_a_submode_with_no_start_action_says_so(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            await self.session.run_submode()
        self.assertIn("nothing to run", caught.exception.message)

    async def test_a_missing_tool_is_refused_before_the_work_starts(self):
        started = self.running_module(requires=("iotsec-no-such-tool-xyz",))
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        with self.assertRaises(CommandError) as caught:
            await self.session.run_submode()
        self.assertIn("iotsec-no-such-tool-xyz", caught.exception.message)
        self.assertEqual(started, [])


class ShowTest(StateTestCase):
    async def test_an_unset_target_is_reported_as_unset(self):
        self.session.enter_module("demo")
        self.session.show_state()
        self.assertIn("target -> (unset)", self.session.stream.getvalue())

    async def test_the_target_is_printed(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        self.session.show_state()
        self.assertIn("target -> /tmp/x.bin", self.session.stream.getvalue())

    async def test_set_default_and_unset_arguments_are_told_apart(self):
        clear_registry()
        register_module(demo_module(arguments=(("kernel", None, ""),
                                               ("timeout", "300", ""),
                                               ("machine", None, ""))))
        self.session = make_session()
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.session.set_argument("machine", "arm-versatilepb")
        self.session.show_state()

        listing = self.session.stream.getvalue()
        self.assertIn("kernel -> (unset)", listing)
        self.assertIn("timeout -> 300 (default)", listing)
        self.assertIn("machine -> arm-versatilepb", listing)

    async def test_show_is_chrome_and_never_reaches_the_sum_buffer(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        self.session.show_state()
        self.assertNotIn("target ->", self.session.buffer.snapshot())

    async def test_show_at_the_main_prompt_says_there_is_no_module(self):
        self.session.show_state()
        self.assertIn("no module active", self.session.stream.getvalue())


class ActiveLookupTest(StateTestCase):

    async def test_the_active_module_is_the_topmost_one(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        await self.session.enter_submode("work")
        self.assertIs(self.session.active_module(), self.module)

    async def test_submodes_are_reported_oldest_first(self):
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        self.assertEqual([sub.name for sub in self.session.active_submodes()],
                         ["work"])

    async def test_entering_another_module_replaces_the_whole_context(self):
        register_module(demo_module(name="other", aliases=()))
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        await self.session.enter_submode("work")
        self.session.enter_module("other")

        self.assertEqual(len(self.session.layers), 1)
        self.assertEqual(self.session.prompt(), "other>")
        self.assertEqual(self.session.active_submodes(), [])
        self.assertIsNone(self.session.target())

    async def test_replacing_a_module_stops_the_work_the_submode_started(self):
        stopped = []

        async def on_run(session, values):
            return "handle"

        def on_exit(session):
            stopped.append(session.work.pop("work", None))

        register_module(demo_module(name="other", aliases=()))
        self.module.submodes["work"].on_run = on_run
        self.module.submodes["work"].on_exit = on_exit
        self.session.enter_module("demo")
        await self.session.enter_submode("work")
        await self.session.run_submode()

        self.session.enter_module("other")
        self.assertEqual(stopped, ["handle"])
        self.assertEqual(self.session.running, set())

    async def test_lookups_stay_bounded_by_the_topmost_module_even_so(self):
        self.session.enter_module("demo")
        self.session.set_target("/tmp/x.bin")
        await self.session.enter_submode("work")
        register_module(demo_module(name="other", aliases=()))
        self.session.push(MODULE, "other", {"target": None})

        self.assertEqual(self.session.active_submodes(), [])
        self.assertIsNone(self.session.target())


if __name__ == "__main__":
    unittest.main()
