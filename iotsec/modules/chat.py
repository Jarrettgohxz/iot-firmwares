from __future__ import annotations

from ..core import Module, register_module, stream_reply


async def _plain(session, line):
    session.transcript.append({"role": "user", "content": line})
    reply = await stream_reply(session, session.transcript)
    session.transcript.append({"role": "assistant", "content": reply})


MODULE = Module(
    name="chat",
    description="talk to the configured model",
    on_plain=_plain,
    prompt_frame=True,
)


@MODULE.command("history", help="print the conversation so far")
async def cmd_history(session):
    if not session.transcript:
        session.print("(the transcript is empty)")
        return
    for turn in session.transcript:
        session.print("%s: %s" % (turn["role"], turn["content"]))


@MODULE.command("reset", help="forget the conversation so far")
async def cmd_reset(session):
    count = len(session.transcript)
    session.transcript[:] = []
    session.print("transcript cleared (%d turns)" % count)


register_module(MODULE)
