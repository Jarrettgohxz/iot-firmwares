"""Shared test fixtures: a session wired to nothing outside the process."""

from __future__ import annotations

import importlib
import io
import sys

from iotsec.buffer import OutputBuffer
from iotsec.config import Config
from iotsec.console import Console
from iotsec.core import Session, clear_registry, register_module

SHIPPED = ("chat", "firmware", "binary", "shell", "labs")

BARE_ENV = {}


class TerminalStream(io.StringIO):
    def isatty(self):
        return True


def make_session(inputs=(), settings=None, env=None, config=None, terminal=False):
    buffer = OutputBuffer()
    stream = TerminalStream() if terminal else io.StringIO()
    console = Console(buffer=buffer, stream=stream)
    if config is None:
        config = Config(settings, env=BARE_ENV if env is None else env)

    session = Session(config, console)
    session.stream = stream
    feed(session, inputs)
    return session


def feed(session, inputs):
    pending = list(inputs)

    async def read(prompt):
        if not pending:
            raise EOFError
        return pending.pop(0)

    session.read = read
    return session


def output(session):
    return session.stream.getvalue()


def fresh_registry():
    clear_registry()
    modules = {}
    for name in SHIPPED:
        module = importlib.import_module("iotsec.modules." + name)
        register_module(module.MODULE)
        modules[name] = module.MODULE
    return modules


def forget_modules():
    for name in list(sys.modules):
        if name.startswith("iotsec.modules.") and not name.endswith("_common"):
            del sys.modules[name]
