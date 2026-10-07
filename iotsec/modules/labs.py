from __future__ import annotations

import re

from ..core import CommandError, Module, Stub, register_module

EXERCISES = ()

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def validate_exercise(value):
    if not _ID.match(value):
        raise CommandError("not an exercise id: %s" % value)
    return value


def list_exercises():
    return list(EXERCISES)


MODULE = Module(
    name="labs",
    description="lab exercises (visit learn.iotsec.tools)",
    accepts_target=True,
    target_provider=list_exercises,
    validate_target=validate_exercise,
)


@MODULE.command("example", help="a placeholder command; replace it")
async def cmd_example(session):
    target = await session.require_target()
    session.print("running example ...")
    raise Stub("example", "the real work for %s goes here" % target)


register_module(MODULE)
