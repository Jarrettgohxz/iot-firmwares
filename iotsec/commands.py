"""The core's own commands: "GLOBALS", "SPECIALS", and the handlers behind them (NOTES-SIMPLE.txt sections 2 and 5)."""

from __future__ import annotations

from . import keys, markdown
from .config import SETTINGS
from .declarations import (_set_example, missing_tools, module_names,
                           registered_modules, resolve_module)
from .errors import CommandError, Quit
from .grammar import (HELP_COLUMN, MAIN, MODULE, SESSION_VERBS, SUBMODE, VERBS,
                      layer_name, verbs_at)
from .llm import LLMError


SUM_MAX_LINES = 200
SUM_MAX_CHARS = 4000

PREPARING = "Waiting for model response ... (esc to cancel)"

REPLY_MARGIN = "  "


async def _global_help(session, args):
    session.show("special commands:")
    for name, text in (
            (":sum [<question>]", "summarise recent output via the model"),
            (":summarize [<question>]", "alias for :sum"),
            (":ask <question>", "one-shot question - not remembered")):
        session.show("  %-*s %s" % (HELP_COLUMN, name, text))

    session.show("")
    session.show("global commands:")
    _list_verbs(session, SESSION_VERBS)

    here = layer_name(session)
    module = session.active_module()
    if module is None:
        session.show("")
        session.show("main commands:")
        _list_verbs(session, verbs_at(MAIN))
        return

    if here == MODULE:
        session.show("")
        session.show("module commands (%s):" % module.prompt_name)
        _list_verbs(session, verbs_at(MODULE))
        _list_commands(session, module)
        return

    submode = session.active_submode()
    session.show("")
    session.show("submode commands (%s):" % submode.name)
    _list_verbs(session, verbs_at(SUBMODE))

    session.show("")
    session.show("module commands (%s):" % module.prompt_name)
    _list_commands(session, module)


def _list_verbs(session, verbs):
    for name, text in verbs:
        session.show("  %-*s %s" % (HELP_COLUMN, name, text))


def _list_commands(session, module):
    if not module.commands:
        session.show("  (none)")
        return
    for name in sorted(module.commands):
        handler = module.commands[name]
        text = handler.help
        missing = missing_tools(session.requires_for(handler))
        if missing:
            text += "  (missing: %s)" % ", ".join(missing)
        session.show("  %-*s %s" % (HELP_COLUMN, name, text))


def _example_line(spelling, example):
    return "  usage: `%s` eg. `%s`" % (spelling, example)


async def _global_load(session, args):
    name = args.strip()
    if not name:
        modules = registered_modules()
        if not modules:
            session.show("no modules registered")
            return
        session.show("modules:")
        for module in modules:
            aliases = ", ".join(module.aliases)
            line = "  %-10s %s" % (module.prompt_name, module.description)
            if aliases:
                line += "  [%s]" % aliases
            session.show(line)
        session.show("")
        session.show(_example_line("load <module>", "load " + modules[0].name))
        return
    session.enter_module(name)


def _empty_target(module):
    directory = getattr(module.target_provider, "directory", None)
    if not directory:
        return CommandError("%s has no targets available" % module.name)
    suffixes = getattr(module.target_provider, "suffixes", ())
    if not suffixes:
        return CommandError("no targets found in %s" % directory,
                            hint="add a file there and try again")
    return CommandError("no targets found in %s" % directory,
                        hint="add a %s file there and try again"
                             % ", ".join(suffixes))


async def _global_target(session, args):
    value = args.strip()
    if not value:
        await session.choose_target()
        return
    if value == "unset":
        previous = session.clear_target()
        if previous is None:
            session.show("target: (already unset)")
        return
    session.set_target(value)


async def _global_use(session, args):
    name = args.strip()
    module = session.active_module()
    if module is None:
        raise CommandError("no active module", hint="`load <module>` first")
    if not name:
        _list_submodes(session, module)
        return
    await session.enter_submode(name)


def _list_submodes(session, module):
    if not module.submodes:
        session.show("module %r has no submodules" % module.name)
        return
    session.show("submodules:")
    for name, submode in module.submodes.items():
        session.show("  %-10s %s" % (name, submode.description))
    session.show("")
    session.show(_example_line("use <submodule>",
                               "use " + next(iter(module.submodes))))


def _list_arguments(session, submode, spelling, example):
    if not submode.arguments:
        session.show("%s declares no arguments" % submode.name)
        return
    session.show("arguments:")
    for name, spec in submode.arguments.items():
        note = ("default: %s" % spec.default if spec.default is not None
                else "no default")
        text = "%s  (%s)" % (spec.help, note) if spec.help else "(%s)" % note
        session.show("  %-10s %s" % (name, text))
    session.show("")
    session.show(_example_line(spelling,
                               example % next(iter(submode.arguments))))


async def _global_set(session, args):
    text = args.strip()
    if not text:
        submode = session.active_submode()
        if submode is None:
            raise CommandError("no submodule active",
                               hint="`use <submodule>` first")
        _list_arguments(session, submode, "set <name>=<value>",
                        "set %s=<value>")
        return
    name, sep, value = text.partition("=")
    name = name.strip()
    if not sep:
        raise CommandError("expected <name>=<value>, got %r" % text,
                           hint="an argument is set as `%s`"
                                % _set_example(session.active_submode()))
    if not name:
        raise CommandError("expected a name before '='")
    value = value.strip()
    if not value:
        raise CommandError("empty value for %r" % name,
                           hint="use `unset %s` to clear it" % name)
    session.set_argument(name, value)


async def _global_unset(session, args):
    name = args.strip()
    if not name:
        submode = session.active_submode()
        if submode is None:
            raise CommandError("no submodule active",
                               hint="`use <submodule>` first")
        _list_arguments(session, submode, "unset <name>", "unset %s")
        return
    had, default = session.unset_argument(name)
    if had and default is not None:
        session.show("%s -> %s (default)" % (name, default))
    elif not had and default is None:
        session.show("%s: (already unset)" % name)


async def _global_run(session, args):
    if args.strip():
        raise CommandError("`run` takes no arguments",
                           hint="set them first: `set <name>=<value>`")
    await session.run_submode()


async def _global_show(session, args):
    if args.strip():
        raise CommandError("`show` takes no argument")
    session.show_state()


def _spell(value):
    return "(unset)" if value is None else str(value)


def _show_config(session):
    config = session.config
    for name in SETTINGS:
        value = _spell(config.get(name))
        if config.is_inherited(name):
            value += " (default)"
        session.show("  %-*s %s" % (HELP_COLUMN - 2, name, value))


async def _global_config(session, args):
    text = args.strip()
    if not text:
        _show_config(session)
        return

    name, separator, value = text.partition("=")
    name = name.strip()
    if not separator:
        raise CommandError("`config` takes `<name>=<value>`",
                           hint="settings: %s" % ", ".join(SETTINGS))
    try:
        changed = session.config.set(name, value)
    except ValueError as exc:
        raise CommandError("config: %s" % exc,
                           hint="settings: %s" % ", ".join(SETTINGS))

    session.forget_llm()

    try:
        path = session.config.save()
    except OSError as exc:
        _show_config(session)
        raise CommandError(
            "config: %s is now %s, but it could not be saved: %s"
            % (name, _spell(changed), exc))

    _show_config(session)
    session.show("  written to %s" % path)


async def _global_context(session, args):
    if args.strip():
        raise CommandError("`context` takes no argument")
    if session.buffer is None:
        raise CommandError("no output buffer in this session")
    text = session.buffer.snapshot(SUM_MAX_LINES, SUM_MAX_CHARS)
    if not text.strip():
        session.note("(nothing buffered yet)")
        return
    session.console.raw(text)


async def _global_clear(session, args):
    session.console.clear()
    if session.buffer is not None:
        session.buffer.clear()


async def _global_exit(session, args):
    if not session.exit():
        raise Quit()


def _release(stream):
    close = getattr(stream, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:
        pass


async def stream_reply(session, messages, sink=None):
    sink = session.print if sink is None else sink
    console = session.console
    prose = markdown.Prose(console.is_terminal, REPLY_MARGIN)

    with keys.cancel_on_escape():
        console.status(PREPARING)
        try:
            stream = session.llm().stream(messages)
        except LLMError as exc:
            console.status()
            raise CommandError(str(exc))
        except KeyboardInterrupt:
            console.status()
            raise CommandError("cancelled")

        parts = []
        error = None
        try:
            for chunk in stream:
                if not parts:
                    console.status()
                sink(prose.feed(chunk), end="")
                parts.append(chunk)
        except LLMError as exc:
            error = CommandError(str(exc))
        except KeyboardInterrupt:
            error = CommandError("cancelled")
        finally:
            console.status()
            _release(stream)

        tail = prose.finish()
        if tail:
            sink(tail, end="")
        if parts:
            sink("")
        if error is not None:
            raise error

    if not parts:
        session.note("(no reply)")
    return "".join(parts)


async def _special_sum(session, args):
    if session.buffer is None:
        raise CommandError("no output buffer in this session")
    text = session.buffer.snapshot(SUM_MAX_LINES, SUM_MAX_CHARS)

    if not text.strip():
        raise CommandError("nothing to summarise yet")
    payload = ("Summarize the following terminal output. "
               "Additional question: %s\n\n%s" % (args, text))
    await stream_reply(session, [{"role": "user", "content": payload}],
                       sink=session.console.raw)


async def _special_ask(session, args):
    if not args.strip():
        raise CommandError("usage: `:ask <question>`")
    await stream_reply(session, [{"role": "user", "content": args}])


GLOBALS = {
    "help": _global_help,
    "load": _global_load,
    "target": _global_target,
    "use": _global_use,
    "set": _global_set,
    "unset": _global_unset,
    "run": _global_run,
    "show": _global_show,
    "config": _global_config,
    "context": _global_context,
    "clear": _global_clear,
    "exit": _global_exit,
}

SPECIALS = {
    "sum": _special_sum,
    "summarize": _special_sum,
    "ask": _special_ask,
}


def _colon_hint(name):
    if name in GLOBALS:
        return "`%s` is spelled without the colon" % name
    return None
