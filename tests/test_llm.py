"""The LLM layer, against a fake provider."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from iotsec import commands
from iotsec.commands import PREPARING, WAITING
from iotsec.config import Config
from iotsec.console import GRAY, colorize
from iotsec.core import CommandError, clear_registry
from iotsec.llm import LLM, LLMError
from tests.support import BARE_ENV, fresh_registry, make_session, output

SETTINGS = {"model": "test/model"}
ENV = {"IOTSEC_API_KEY": "sk-test"}


def configured(settings=None, env=None):
    return Config(SETTINGS if settings is None else settings,
                  env=ENV if env is None else env)


def chunk(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


class FakeLitellm:
    def __init__(self, chunks=(), error=None, error_midway=False):
        self.chunks = list(chunks)
        self.error = error
        self.error_midway = error_midway
        self.calls = []

    def completion(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None and not self.error_midway:
            raise self.error
        return self._generate()

    def _generate(self):
        for index, part in enumerate(self.chunks):
            if self.error is not None and self.error_midway and index == 1:
                raise self.error
            yield part


def fake_provider(**kwargs):
    return mock.patch.dict(sys.modules, {"litellm": FakeLitellm(**kwargs)})


class ConfigValueTest(unittest.TestCase):
    def test_no_llm_setting_has_a_default(self):
        config = Config(env=BARE_ENV)
        self.assertIsNone(config.model)
        self.assertIsNone(config.api_key)
        self.assertIsNone(config.api_base)
        self.assertIsNone(config.temperature)
        self.assertIsNone(config.system_prompt)

    def test_the_api_key_is_the_one_thing_read_from_the_environment(self):
        config = Config({"model": "m"}, env=ENV)
        self.assertEqual(config.api_key, "sk-test")
        self.assertEqual(config.model, "m")

    def test_temperature_is_a_float_not_the_string_that_was_typed(self):
        self.assertEqual(Config({"temperature": "0.2"}, env=BARE_ENV).temperature,
                         0.2)
        self.assertEqual(Config({"temperature": 1}, env=BARE_ENV).temperature,
                         1.0)

    def test_llm_missing_names_both_required_values_in_a_stable_order(self):
        self.assertEqual(Config(env=BARE_ENV).llm_missing(),
                         ("model", "IOTSEC_API_KEY"))
        self.assertEqual(Config({"model": "m"}, env=BARE_ENV).llm_missing(),
                         ("IOTSEC_API_KEY",))
        self.assertEqual(configured().llm_missing(), ())

    def test_set_validates_against_the_table(self):
        config = Config(env=BARE_ENV)
        self.assertEqual(config.set("temperature", "0.5"), 0.5)
        self.assertEqual(config.temperature, 0.5)
        with self.assertRaises(ValueError):
            config.set("temperature", "warm")
        with self.assertRaises(ValueError):
            config.set("modelz", "m")

    def test_an_empty_value_clears_a_setting_rather_than_failing(self):
        config = Config({"model": "m", "temperature": "0.5"}, env=BARE_ENV)
        self.assertIsNone(config.set("model", ""))
        self.assertIsNone(config.set("temperature", "   "))
        self.assertIsNone(config.model)
        self.assertIsNone(config.temperature)


class ConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(prefix="iotsec-cfg-")
        self.addCleanup(self.dir.cleanup)
        self.baked = os.path.join(self.dir.name, "app.json")
        self.mounted = os.path.join(self.dir.name, "workspace.json")

    def write(self, path, payload):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)

    def test_a_missing_file_is_not_a_problem(self):
        config = Config.load({}, paths=(self.baked,))
        self.assertEqual(config.problems, [])
        self.assertIsNone(config.model)

    def test_a_later_file_wins_key_by_key(self):
        self.write(self.baked, {"model": "baked", "api_base": "http://baked"})
        self.write(self.mounted, {"model": "mine"})
        config = Config.load({}, paths=(self.baked, self.mounted))
        self.assertEqual(config.model, "mine")
        self.assertEqual(config.api_base, "http://baked")

    def test_an_explicit_null_in_a_later_file_clears_a_value(self):
        self.write(self.baked, {"model": "baked"})
        self.write(self.mounted, {"model": None})
        self.assertIsNone(Config.load({}, paths=(self.baked, self.mounted)).model)

    def test_the_last_file_read_is_where_a_change_is_written(self):
        config = Config.load({}, paths=(self.baked, self.mounted))
        self.assertEqual(config.writable, self.mounted)

    def test_save_writes_only_the_settings_that_are_set(self):
        config = Config.load({}, paths=(self.mounted,))
        config.set("model", "m")
        config.set("temperature", "0.3")
        path = config.save()
        self.assertEqual(path, self.mounted)
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle),
                             {"model": "m", "temperature": 0.3})

        reloaded = Config.load({}, paths=(self.mounted,))
        self.assertEqual(reloaded.model, "m")
        self.assertEqual(reloaded.temperature, 0.3)

    def test_a_saved_workspace_file_leaves_the_defaults_alone(self):
        self.write(self.baked, {"temperature": 0.3, "api_base": "http://baked"})
        config = Config.load({}, paths=(self.baked, self.mounted))
        config.set("model", "mine")
        config.save()

        reloaded = Config.load({}, paths=(self.baked, self.mounted))
        self.assertEqual(reloaded.model, "mine")
        self.assertEqual(reloaded.temperature, 0.3)
        self.assertEqual(reloaded.api_base, "http://baked")

    def test_save_does_not_pin_a_setting_inherited_from_the_defaults(self):
        self.write(self.baked, {"temperature": 0.3})
        config = Config.load({}, paths=(self.baked, self.mounted))
        config.set("model", "mine")
        config.save()
        with open(self.mounted, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"model": "mine"})

    def test_clearing_a_setting_reverts_to_the_default(self):
        self.write(self.baked, {"temperature": 0.3})
        config = Config.load({}, paths=(self.baked, self.mounted))
        config.set("temperature", "0.9")
        config.save()
        self.assertFalse(config.is_inherited("temperature"))
        self.assertEqual(
            Config.load({}, paths=(self.baked, self.mounted)).temperature, 0.9)

        config.set("temperature", "")
        config.save()
        self.assertEqual(config.temperature, 0.3)
        self.assertTrue(config.is_inherited("temperature"))
        self.assertEqual(
            Config.load({}, paths=(self.baked, self.mounted)).temperature, 0.3)

    def test_a_config_with_no_paths_inherits_nothing(self):
        config = Config({"model": "m"}, env=BARE_ENV)
        self.assertFalse(config.is_inherited("model"))

    def test_save_reports_rather_than_pretends_when_there_is_nowhere_to_write(self):
        config = Config.load({}, paths=())
        self.assertIsNone(config.writable)
        with self.assertRaises(OSError):
            config.save()

    def test_a_config_that_is_not_an_object_is_reported(self):
        self.write(self.mounted, ["not", "an", "object"])
        config = Config.load({}, paths=(self.mounted,))
        self.assertEqual(len(config.problems), 1)
        self.assertIn("expected a JSON object", config.problems[0])

    def test_a_value_that_will_not_parse_is_reported_and_ignored(self):
        self.write(self.mounted, {"temperature": "warm", "model": "m"})
        config = Config.load({}, paths=(self.mounted,))
        self.assertIsNone(config.temperature)
        self.assertEqual(config.model, "m")
        self.assertIn("temperature", config.problems[0])

    def test_an_unknown_key_is_reported_and_ignored(self):
        self.write(self.mounted, {"temp": "0.5"})
        config = Config.load({}, paths=(self.mounted,))
        self.assertIn("unknown setting", config.problems[0])
        self.assertEqual(list(config.values()),
                         ["model", "api_base", "temperature", "system_prompt"])


class ConfigCommandTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()
        self.dir = tempfile.TemporaryDirectory(prefix="iotsec-cfg-")
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "config.json")

    def session_with(self, settings=None, env=None):
        return make_session(
            config=Config(settings, env=BARE_ENV if env is None else env,
                          paths=(self.path,)))

    async def test_bare_config_lists_every_setting_and_says_which_are_unset(self):
        session = self.session_with()
        await session.dispatch("config")
        listing = output(session)
        for name in ("model", "api_base", "temperature", "system_prompt"):
            self.assertIn(name, listing)
        self.assertIn("(unset)", listing)

    async def test_the_listing_marks_a_value_that_came_from_the_defaults(self):
        baked = os.path.join(self.dir.name, "config.defaults.json")
        with open(baked, "w", encoding="utf-8") as handle:
            json.dump({"temperature": 0.3}, handle)
        session = make_session(config=Config.load({}, paths=(baked, self.path)))
        await session.dispatch("config")
        self.assertIn("0.3 (default)", output(session))

    async def test_the_listing_is_chrome_and_never_enters_the_buffer(self):
        session = self.session_with()
        await session.dispatch("config")
        self.assertEqual(session.buffer.snapshot(), "")

    async def test_a_change_is_written_to_the_config_file(self):
        session = self.session_with()
        await session.dispatch("config temperature=0.2")
        self.assertEqual(session.config.temperature, 0.2)
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["temperature"], 0.2)
        self.assertIn("written to", output(session))

    async def test_a_change_survives_into_a_config_reloaded_from_the_file(self):
        session = self.session_with()
        await session.dispatch("config model=other/model")
        self.assertEqual(Config.load({}, paths=(self.path,)).model, "other/model")

    async def test_an_empty_value_clears_a_setting(self):
        session = self.session_with(settings={"model": "m"})
        await session.dispatch("config model=")
        self.assertIsNone(session.config.model)
        self.assertIsNone(Config.load({}, paths=(self.path,)).model)

    async def test_a_value_may_contain_spaces_and_equals_signs(self):
        session = self.session_with()
        await session.dispatch("config system_prompt=be terse; x=1")
        self.assertEqual(session.config.system_prompt, "be terse; x=1")

    async def test_a_bad_value_is_refused_and_nothing_is_written(self):
        session = self.session_with()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("config temperature=warm")
        self.assertIn("expected a number", caught.exception.message)
        self.assertIn("model", caught.exception.hint)
        self.assertIsNone(session.config.temperature)
        self.assertFalse(os.path.exists(self.path))

    async def test_an_unknown_setting_is_refused_with_the_valid_names(self):
        session = self.session_with()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("config temp=0.5")
        self.assertIn("unknown setting", caught.exception.message)
        self.assertIn("temperature", caught.exception.hint)

    async def test_a_missing_equals_is_a_usage_error(self):
        session = self.session_with()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("config model")
        self.assertIn("<name>=<value>", caught.exception.message)

    async def test_a_change_rebuilds_the_client(self):
        session = self.session_with(settings=SETTINGS, env=ENV)
        first = session.llm()
        await session.dispatch("config model=other/model")
        self.assertEqual(session.config.model, "other/model")
        self.assertIsNot(session.llm(), first)

    async def test_a_change_that_cannot_be_saved_says_the_change_is_still_live(self):
        session = make_session(settings={"model": "m"})
        with self.assertRaises(CommandError) as caught:
            await session.dispatch("config model=other")
        self.assertIn("is now other", caught.exception.message)
        self.assertIn("could not be saved", caught.exception.message)
        self.assertEqual(session.config.model, "other")


class CheckTest(unittest.TestCase):

    def test_a_missing_model_is_named_with_how_to_set_it(self):
        with self.assertRaises(LLMError) as caught:
            LLM(Config({}, env=ENV)).check()
        self.assertIn("model is not set", str(caught.exception))
        self.assertIn("config model=<name>", str(caught.exception))

    def test_two_missing_values_agree_with_their_verb_and_name_both_remedies(self):
        with self.assertRaises(LLMError) as caught:
            LLM(Config(env=BARE_ENV)).check()
        message = str(caught.exception)
        self.assertIn("model, IOTSEC_API_KEY are not set", message)
        self.assertIn(".env", message)

    def test_a_missing_package_says_what_to_install(self):
        with mock.patch.dict(sys.modules, {"litellm": None}):
            with self.assertRaises(LLMError) as caught:
                LLM(configured()).check()
        self.assertIn("litellm is not installed", str(caught.exception))
        self.assertIn("pip install litellm", str(caught.exception))


class StreamTest(unittest.TestCase):

    def setUp(self):
        self.llm = LLM(configured())

    def test_the_checks_run_before_anything_is_iterated(self):
        with mock.patch.dict(sys.modules, {"litellm": None}):
            with self.assertRaises(LLMError):
                self.llm.stream([{"role": "user", "content": "hi"}])

    def test_chunks_are_yielded_in_order(self):
        with fake_provider(chunks=[chunk("a"), chunk("b"), chunk("c")]):
            self.llm = LLM(configured())
            self.assertEqual(
                list(self.llm.stream([{"role": "user", "content": "hi"}])),
                ["a", "b", "c"])

    def test_empty_deltas_are_skipped_rather_than_yielded_as_empty_strings(self):
        with fake_provider(chunks=[chunk("a"), chunk(None), chunk("")]):
            self.llm = LLM(configured())
            self.assertEqual(
                list(self.llm.stream([{"role": "user", "content": "hi"}])),
                ["a"])

    def test_a_provider_failure_becomes_an_llm_error(self):
        with fake_provider(error=RuntimeError("connection reset")):
            self.llm = LLM(configured())
            with self.assertRaises(LLMError) as caught:
                list(self.llm.stream([{"role": "user", "content": "hi"}]))
        self.assertIn("connection reset", str(caught.exception))

    def test_a_failure_midway_still_becomes_an_llm_error(self):
        with fake_provider(chunks=[chunk("a"), chunk("b")],
                           error=RuntimeError("dropped"),
                           error_midway=True):
            self.llm = LLM(configured())
            received = []
            with self.assertRaises(LLMError):
                for part in self.llm.stream([{"role": "user", "content": "hi"}]):
                    received.append(part)
        self.assertEqual(received, ["a"])

    def test_complete_collects_the_stream(self):
        with fake_provider(chunks=[chunk("one "), chunk("two")]):
            self.llm = LLM(configured())
            self.assertEqual(
                self.llm.complete([{"role": "user", "content": "hi"}]),
                "one two")


class KwargsTest(unittest.TestCase):
    def _kwargs(self, settings=None, env=None):
        return LLM(configured(settings, env))._kwargs(
            [{"role": "user", "content": "hi"}], None)

    def test_only_the_model_and_messages_are_sent_when_nothing_else_is_set(self):
        kwargs = self._kwargs()
        self.assertEqual(kwargs["model"], "test/model")
        self.assertTrue(kwargs["stream"])
        self.assertNotIn("api_base", kwargs)
        self.assertNotIn("temperature", kwargs)

    def test_optional_values_are_passed_when_they_are_set(self):
        kwargs = self._kwargs({"model": "m", "api_base": "http://localhost:4000",
                               "temperature": "0.2"})
        self.assertEqual(kwargs["api_base"], "http://localhost:4000")
        self.assertEqual(kwargs["temperature"], 0.2)

    def test_the_api_key_is_never_a_default_string(self):
        kwargs = self._kwargs()
        self.assertEqual(kwargs["api_key"], "sk-test")

    def test_a_system_prompt_is_prepended_only_when_there_is_one(self):
        without = self._kwargs()
        self.assertEqual(without["messages"][0]["role"], "user")
        with_prompt = self._kwargs({"model": "m", "system_prompt": "be terse"})
        self.assertEqual(with_prompt["messages"][0]["role"], "system")
        self.assertEqual(with_prompt["messages"][0]["content"], "be terse")


class SpecialIntegrationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_sum_with_nothing_to_summarise_says_so(self):
        session = make_session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch(":sum")
        self.assertIn("nothing to summarise", caught.exception.message)

    async def test_sum_without_a_model_reports_what_to_set_not_a_traceback(self):
        session = make_session()
        session.print("some output")
        with self.assertRaises(CommandError) as caught:
            await session.dispatch(":sum")
        self.assertIn("model, IOTSEC_API_KEY are not set", caught.exception.message)
        self.assertIn("config model=<name>", caught.exception.message)

    async def test_ask_without_a_question_is_a_usage_error(self):
        session = make_session()
        with self.assertRaises(CommandError) as caught:
            await session.dispatch(":ask")
        self.assertIn("`:ask <question>`", caught.exception.message)

    async def test_the_sum_reply_is_chrome_and_does_not_feed_back_in(self):
        session = make_session(settings=SETTINGS, env=ENV)
        session.print("some output")
        with fake_provider(chunks=[chunk("the summary")]):
            await session.dispatch(":sum")
        self.assertIn("the summary", output(session))
        self.assertNotIn("the summary", session.buffer.snapshot())
        self.assertIn("some output", session.buffer.snapshot())

    async def test_the_reply_is_indented_off_the_left_edge(self):
        session = make_session(settings=SETTINGS, env=ENV)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        self.assertIn("  an answer", output(session))

    async def test_the_ask_reply_is_output_and_is_summarisable(self):
        session = make_session(settings=SETTINGS, env=ENV)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask what is this")
        self.assertIn("an answer", output(session))
        self.assertIn("an answer", session.buffer.snapshot())

    async def test_the_request_carries_the_buffer_and_the_extra_question(self):
        session = make_session(settings=SETTINGS, env=ENV)
        session.print("boot log line")
        with fake_provider(chunks=[chunk("ok")]):
            await session.dispatch(":sum what failed")
            sent = sys.modules["litellm"].calls[0]["messages"][-1]["content"]
        self.assertIn("boot log line", sent)
        self.assertIn("what failed", sent)
        self.assertIn("Summarize", sent)

    async def test_a_failed_call_is_reported_and_the_reply_is_not_buffered(self):
        session = make_session(settings=SETTINGS, env=ENV)
        session.print("some output")
        with fake_provider(chunks=[chunk("partial"), chunk("more")],
                           error=RuntimeError("dropped"),
                           error_midway=True):
            with self.assertRaises(CommandError) as caught:
                await session.dispatch(":ask hello")
        self.assertIn("dropped", caught.exception.message)
        self.assertIn("partial", output(session))


class WaitingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_a_terminal_shows_the_wait_and_then_takes_it_away(self):
        session = make_session(settings=SETTINGS, env=ENV, terminal=True)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")

        text = output(session)
        self.assertIn(WAITING, text)
        after = text[text.index(WAITING) + len(WAITING):]
        self.assertIn("\r", after[:16], repr(after[:20]))
        self.assertIn("an answer", after)

    async def test_a_pipe_is_never_shown_it(self):
        session = make_session(settings=SETTINGS, env=ENV)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        self.assertNotIn(WAITING, output(session))

    async def test_it_never_reaches_the_buffer_that_sum_reads(self):
        session = make_session(settings=SETTINGS, env=ENV, terminal=True)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        self.assertNotIn(WAITING, session.buffer.snapshot())

    async def test_it_is_drawn_before_the_call_can_fail(self):
        session = make_session(terminal=True)
        with self.assertRaises(CommandError):
            await session.dispatch(":ask hi")
        self.assertNotIn(WAITING, output(session))


class CancelTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    async def test_cancelling_reports_itself_and_keeps_what_arrived(self):
        session = make_session(settings=SETTINGS, env=ENV)
        with fake_provider(chunks=[chunk("half an "), chunk("answer")],
                           error=KeyboardInterrupt(), error_midway=True):
            with self.assertRaises(CommandError) as caught:
                await session.dispatch(":ask hi")
        self.assertEqual(caught.exception.message, "cancelled")
        self.assertIn("half an ", output(session))
        self.assertNotIn("answer", output(session))

    async def test_a_cancelled_chat_turn_leaves_no_assistant_reply(self):
        fresh_registry()
        session = make_session(settings=SETTINGS, env=ENV)
        session.enter_module("chat")
        with fake_provider(chunks=[chunk("half an "), chunk("answer")],
                           error=KeyboardInterrupt(), error_midway=True):
            with self.assertRaises(CommandError):
                await session.dispatch("hello there")
        self.assertEqual([turn["role"] for turn in session.transcript],
                         ["user"])
        self.assertEqual(session.transcript[0]["content"], "hello there")

    async def test_cancelling_before_anything_arrives_says_nothing_else(self):
        session = make_session(settings=SETTINGS, env=ENV)
        with fake_provider(chunks=[chunk(None), chunk("answer")],
                           error=KeyboardInterrupt(), error_midway=True):
            with self.assertRaises(CommandError):
                await session.dispatch(":ask hi")
        self.assertNotIn("(no reply)", output(session))


class PrepareTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        clear_registry()

    def session(self, terminal=False, inputs=()):
        return make_session(settings=SETTINGS, env=ENV, terminal=terminal,
                            inputs=inputs)

    async def test_the_preparing_line_covers_the_checks(self):
        session = self.session(terminal=True)
        with mock.patch.object(LLM, "check",
                               side_effect=LLMError("LLM unavailable: nope")):
            with self.assertRaises(CommandError):
                await session.dispatch(":ask hi")
        text = output(session)
        self.assertIn(colorize(PREPARING, GRAY), text)
        after = text[text.index(PREPARING) + len(PREPARING):]
        self.assertIn("\r", after[:16], repr(after[:24]))

    async def test_the_wait_line_replaces_it_rather_than_following_it(self):
        session = self.session(terminal=True)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        text = output(session)
        self.assertLess(text.index(PREPARING), text.index(WAITING))
        after = text[text.index(PREPARING) + len(PREPARING):]
        self.assertIn("\r", after[:16], repr(after[:24]))

    async def test_a_pipe_is_never_shown_it(self):
        session = self.session()
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        text = output(session)
        self.assertNotIn(PREPARING, text)
        self.assertNotIn("\x1b[", text)

    async def test_it_never_reaches_the_buffer_that_sum_reads(self):
        session = self.session(terminal=True)
        with fake_provider(chunks=[chunk("an answer")]):
            await session.dispatch(":ask hi")
        self.assertNotIn(PREPARING, session.buffer.snapshot())

    async def test_cancelling_during_the_checks_is_reported_not_raised(self):
        session = self.session()
        with mock.patch.object(LLM, "check", side_effect=KeyboardInterrupt):
            with self.assertRaises(CommandError) as caught:
                await session.dispatch(":ask hi")
        self.assertEqual(caught.exception.message, "cancelled")

    async def test_cancelling_during_the_checks_says_nothing_else(self):
        session = self.session(terminal=True)
        with mock.patch.object(LLM, "check", side_effect=KeyboardInterrupt):
            with self.assertRaises(CommandError):
                await session.dispatch(":ask hi")
        self.assertNotIn("(no reply)", output(session))

    async def test_cancelling_during_the_checks_does_not_end_the_session(self):
        fresh_registry()
        session = self.session(inputs=["load chat", "hello", "exit", "exit"])
        with mock.patch.object(LLM, "check", side_effect=KeyboardInterrupt):
            await session.run()
        self.assertIn("error: cancelled", output(session))
        self.assertEqual([turn["role"] for turn in session.transcript],
                         ["user"])


class ReleaseTest(unittest.TestCase):
    def test_a_stream_is_closed(self):
        stream = mock.Mock()
        commands._release(stream)
        stream.close.assert_called_once_with()

    def test_a_stream_without_close_is_left_alone(self):
        commands._release(iter(["a"]))

    def test_a_close_that_fails_is_swallowed(self):
        stream = mock.Mock()
        stream.close.side_effect = RuntimeError("already broken")
        commands._release(stream)


if __name__ == "__main__":
    unittest.main()
