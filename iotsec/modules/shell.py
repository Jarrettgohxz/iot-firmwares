"""
-> "on_plain" receives every line that is not a global
-> "help", "use", "target", "exit" and special commands starting with ":" still gets invoked as it is, because globals and specials are matched before this
-> important note: "asyncio.to_thread", "run_tool" blocks, and the
REPL is a single event loop, so blocking it would freeze everything else
"""

from __future__ import annotations

import asyncio

from ..core import Module, register_module
from ._common import run_tool, shell_executable

async def _plain(session, line):
    """directly passes the line to the shell, unchanged. The input line is NOT tokenised to prevent issues with quoting, pipes and redirection
    """
    shell = shell_executable()
    await asyncio.to_thread(run_tool, session, [shell, "-c", line])


MODULE = Module(
    name="shell",
    aliases=("sh",),
    description="directly access the compiled security tools in the Docker environment (eg. binwalk, etc.)",
    on_plain=_plain,
)


register_module(MODULE)
