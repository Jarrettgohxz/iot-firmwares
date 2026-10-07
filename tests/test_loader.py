"""Discovery: importing every file, and surviving the ones that break."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

from iotsec.core import (clear_registry, registered_modules, resolve_module,
                         reset_tool_cache)
from iotsec.loader import load_modules
from tests.support import forget_modules

GOOD = """
from iotsec.core import Module, register_module
register_module(Module(name="good", description="loaded from a temp package"))
"""

BROKEN = "raise RuntimeError('boom at import time')\n"


def _write(path, text):
    with open(path, "w") as handle:
        handle.write(text)


class DiscoveryTest(unittest.TestCase):

    def setUp(self):
        clear_registry()
        forget_modules()
        reset_tool_cache()

    def test_it_finds_every_shipped_module(self):
        modules, failures = load_modules()
        self.assertEqual(failures, [])
        self.assertEqual(sorted(module.name for module in modules),
                         ["binary", "chat", "firmware", "labs", "shell"])

    def test_underscore_prefixed_files_are_not_modules(self):
        load_modules()
        self.assertIsNone(resolve_module("_common"))
        self.assertIsNone(resolve_module("common"))

    def test_an_alias_resolves_to_its_module(self):
        load_modules()
        self.assertEqual(resolve_module("fw").name, "firmware")
        self.assertEqual(resolve_module("sh").name, "shell")

    def test_a_module_is_registered_once_however_many_aliases_it_has(self):
        load_modules()
        names = [module.name for module in registered_modules()]
        self.assertEqual(len(names), len(set(names)))

    def test_a_cached_import_does_not_re_register(self):
        load_modules()
        modules, failures = load_modules()
        self.assertEqual(modules, [])
        self.assertEqual(failures, [])


class FailureTest(unittest.TestCase):
    def setUp(self):
        clear_registry()

    def _package(self, tmp):
        package = os.path.join(tmp, "tmppkg")
        os.mkdir(package)
        _write(os.path.join(package, "__init__.py"), "")
        _write(os.path.join(package, "broken.py"), BROKEN)
        _write(os.path.join(package, "good.py"), GOOD)
        _write(os.path.join(package, "_shared.py"), BROKEN)
        return package

    def test_a_broken_file_is_reported_by_name_and_the_rest_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._package(tmp)
            sys.path.insert(0, tmp)
            try:
                reported = []
                modules, failures = load_modules(
                    "tmppkg",
                    on_error=lambda name, error: reported.append(name))
            finally:
                sys.path.remove(tmp)
                for name in list(sys.modules):
                    if name == "tmppkg" or name.startswith("tmppkg."):
                        del sys.modules[name]

        self.assertEqual([name for name, _ in failures], ["broken"])
        self.assertEqual(reported, ["broken"])
        self.assertEqual([module.name for module in modules], ["good"])

    def test_a_broken_underscore_file_is_skipped_entirely(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._package(tmp)
            sys.path.insert(0, tmp)
            try:
                modules, failures = load_modules("tmppkg")
            finally:
                sys.path.remove(tmp)
                for name in list(sys.modules):
                    if name == "tmppkg" or name.startswith("tmppkg."):
                        del sys.modules[name]

        self.assertNotIn("_shared", [name for name, _ in failures])

    def test_without_a_callback_the_failure_is_still_returned(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._package(tmp)
            sys.path.insert(0, tmp)
            try:
                _, failures = load_modules("tmppkg")
            finally:
                sys.path.remove(tmp)
                for name in list(sys.modules):
                    if name == "tmppkg" or name.startswith("tmppkg."):
                        del sys.modules[name]

        self.assertEqual(len(failures), 1)
        self.assertIsInstance(failures[0][1], RuntimeError)


if __name__ == "__main__":
    unittest.main()
