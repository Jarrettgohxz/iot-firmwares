from __future__ import annotations

from ..core import Module, Stub, register_module
from ..paths import workspace_dir
from ._common import file_targets, require_file

MODULE = Module(
    name="binary",
    aliases=("bin",),
    description="binary tools",
    accepts_target=True,
    target_provider=file_targets(workspace_dir("binaries")),
    validate_target=require_file,
)


@MODULE.command("example", help="a placeholder command; replace it")
async def cmd_example(session):
    target = await session.require_target()
    session.print("running example ...")
    raise Stub("example", "the real work for %s goes here" % target)


register_module(MODULE)
