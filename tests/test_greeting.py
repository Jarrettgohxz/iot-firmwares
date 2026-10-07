"""The startup greeting, captured from a stream."""

from __future__ import annotations

import io
import unittest

import main
from iotsec.config import Config
from iotsec.console import Console
from iotsec.core import registered_modules
from tests.support import BARE_ENV, fresh_registry

ENV = {"IOTSEC_API_KEY": "sk-test"}


def greeting(settings=None, env=None):
    fresh_registry()
    console = Console(stream=io.StringIO())
    config = Config(settings, env=BARE_ENV if env is None else env)
    main._greeting(console, config, registered_modules())
    return console.stream.getvalue()


class LlmRowTest(unittest.TestCase):

    def test_the_model_in_use_is_named(self):
        text = greeting({"model": "deepseek/deepseek-chat"}, ENV)
        self.assertIn("deepseek/deepseek-chat", text)
        self.assertNotIn("not set", text)

    def test_a_model_that_is_set_is_still_named_while_the_key_is_missing(self):
        text = greeting({"model": "deepseek/deepseek-chat"})
        self.assertIn("deepseek/deepseek-chat", text)
        self.assertIn("IOTSEC_API_KEY is not set", text)

    def test_nothing_configured_names_both_values_and_all_three_features(self):
        text = greeting()
        self.assertIn("model, IOTSEC_API_KEY are not set", text)
        for feature in ("chat", ":sum", ":ask"):
            self.assertIn(feature, text)

    def test_a_missing_model_alone_agrees_with_its_verb(self):
        text = greeting(env=ENV)
        self.assertIn("model is not set", text)
        self.assertNotIn("IOTSEC_API_KEY", text)

    def test_a_model_that_is_set_but_unusable_is_reported_before_the_banner(self):
        self.assertIn("LLM", greeting({"model": "m"}))


class ModuleRowTest(unittest.TestCase):

    def test_the_row_lists_the_prompt_names(self):
        text = greeting()
        self.assertIn("firmware", text)
        for name in ("chat", "shell", "labs", "binary"):
            self.assertIn(name, text)


if __name__ == "__main__":
    unittest.main()
