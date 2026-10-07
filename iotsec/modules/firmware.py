from __future__ import annotations

from ..core import Module, Stub, Submode, register_module
from ..paths import workspace_dir
from ._common import file_targets, require_file


emulation = Submode(
    "emulation",
    description="run firmware emulation",
    arguments=(
        ("mode", None, "debug, kernel"),
    ),
    needs_target=True,
    set_example="set mode=debug",
    requires=(),
    on_run=None,
    on_exit=None,
)


async def run_emulation(session, values):
    target = await session.require_target()
    session.print("running emulation ...")
    return start_emulation(session, target, values)


def stop_emulation(session):
    handle = session.work.pop("emulation", None)
    if handle is None:
        return
    session.print("stopping emulation ...")


emulation.on_run = run_emulation
emulation.on_exit = stop_emulation


MODULE = Module(
    name="firmware",
    aliases=("fw",),
    prompt_name="firmware",
    description="firmware tools",
    accepts_target=True,
    target_provider=file_targets(
        workspace_dir("firmwares"),
        (".bin", ".img", ".hex", ".elf", ".trx", ".chk", ".rom")),
    validate_target=require_file,
    requires=("binwalk",),
    submodes={"emulation": emulation},
)


@MODULE.command("unpack", help="unpack firmware to retrieve filesystem")
async def cmd_unpack(session):
    target = await session.require_target()
    session.print("running unpack ...")
    raise Stub("unpack", "the real work for %s goes here" % target)


def start_emulation(session, target, values):
    raise Stub("emulation", "the QEMU launch of %s (%s) goes here"
               % (target, _values(values)))


def _values(values):
    given = ["%s=%s" % (name, value)
             for name, value in values.items() if value is not None]
    return ", ".join(given) if given else "none set"


register_module(MODULE)
