"""The runtime: the layer stack, the session that owns it, and the REPL (NOTES-SIMPLE.txt sections 3, 4 and 7)."""

from __future__ import annotations

import asyncio
import os
import signal
import sys

from . import keys
from .commands import GLOBALS, SPECIALS, _colon_hint, _empty_target
from .console import GRAY, colorize
from .declarations import (_unknown_argument_hint, missing_tools, module_names,
                           resolve_module)
from .errors import CommandError, Quit
from .grammar import (MAX_LAYERS, MODULE, SUBMODE, check_verb_layer,
                      layer_name)
from .llm import LLM


class Layer:
    __slots__ = ("kind", "value", "data")

    def __init__(self, kind, value, data=None):
        self.kind = kind
        self.value = value
        self.data = {} if data is None else data

    def __repr__(self):
        return "(%s,%s)" % (self.kind, self.value)


class Session:
    def __init__(self, config, console, registry=None):
        self.config = config
        self.console = console
        self.buffer = getattr(console, "buffer", None)
        self.layers = []
        self.transcript = []
        self.work = {}
        self.running = set()
        self._llm = None
        self.read, self.read_draws_prompt = default_reader(
            getattr(console, "stream", None))

    def print(self, text="", end="\n"):
        self.console.print(text, end=end)

    def show(self, text="", end="\n"):
        self.console.show(text, end=end)

    def note(self, text):
        self.show(self.console.paint(text, GRAY))

    def report(self, text):
        self.print(self.console.mark_commands(text))

    def llm(self):
        if self._llm is None:
            self._llm = LLM(self.config)
        return self._llm

    def forget_llm(self):
        self._llm = None

    def module_index(self):
        for index in range(len(self.layers) - 1, -1, -1):
            if self.layers[index].kind == MODULE:
                return index
        return None

    def active_module(self):
        index = self.module_index()
        if index is None:
            return None
        return resolve_module(self.layers[index].value)

    def module_layer(self):
        index = self.module_index()
        return None if index is None else self.layers[index]

    def submode_layer(self):
        index = self.module_index()
        if index is None:
            return None
        for layer in reversed(self.layers[index + 1:]):
            if layer.kind == SUBMODE:
                return layer
        return None

    def active_submodes(self):
        index = self.module_index()
        if index is None:
            return []
        module = self.active_module()
        found = []
        for layer in self.layers[index + 1:]:
            if layer.kind != SUBMODE:
                continue
            submode = module.submodes.get(layer.value) if module else None
            if submode is not None:
                found.append(submode)
        return found

    def submode_of(self, layer):
        module = self.active_module()
        if module is None or layer is None:
            return None
        return module.submodes.get(layer.value)

    def active_submode(self):
        return self.submode_of(self.submode_layer())

    def target(self):
        layer = self.module_layer()
        return None if layer is None else layer.data.get("target")

    def arguments(self):
        layer = self.submode_layer()
        return None if layer is None else layer.data["args"]

    def prompt(self):
        index = self.module_index()
        if index is None:
            return "iotsec.tools>"
        module = resolve_module(self.layers[index].value)
        label = module.prompt_name if module is not None else "?"
        submodes = self.active_submodes()
        if submodes:
            label += ":" + submodes[-1].name
        return label + ">"

    def frame(self):
        index = self.module_index()
        if index is None:
            return ""
        module = resolve_module(self.layers[index].value)
        if module is None or not module.prompt_frame:
            return ""
        return "─" * max(1, self.console.width - 1)

    def push(self, kind, value, data=None):
        if len(self.layers) >= MAX_LAYERS:
            raise CommandError(
                "too many active layers (max %d); `exit` first" % MAX_LAYERS)
        self.layers.append(Layer(kind, value, data))

    def enter_module(self, name):
        module = resolve_module(name)
        if module is None:
            raise CommandError("unknown module %r" % name,
                               hint="try one of: %s" % ", ".join(module_names()))
        index = self.module_index()
        if index is not None:
            if self.layers[index].value == module.name:
                return module
            while len(self.layers) > index:
                self.exit()
        self.push(MODULE, module.name, {"target": None})
        return module

    def set_target(self, value):
        module = self.active_module()
        if module is None:
            raise CommandError("no active module", hint="`load <module>` first")
        if not module.accepts_target:
            raise CommandError("module %r does not accept a target" % module.name)
        if not value:
            raise CommandError("usage: `target <value>`")

        active = self.active_submodes()
        if active:
            raise CommandError("cannot change the target from %s" % active[-1].name,
                               hint="`exit` the submodule first")

        value = os.path.expanduser(value)
        if module.validate_target is not None:
            module.validate_target(value)
        self.module_layer().data["target"] = value
        return value

    def clear_target(self):
        module = self.active_module()
        if module is None:
            raise CommandError("no active module", hint="`load <module>` first")
        active = self.active_submodes()
        if active:
            raise CommandError("cannot unset the target from %s" % active[-1].name,
                               hint="`exit` the submodule first")
        previous = self.module_layer().data.get("target")
        self.module_layer().data["target"] = None
        return previous

    async def enter_submode(self, name):
        module = self.active_module()
        if module is None:
            raise CommandError("no active module", hint="`load <module>` first")
        submode = module.submodes.get(name)
        if submode is None:
            raise CommandError("module %r has no submodule %r"
                               % (module.name, name))
        active = self.active_submodes()
        if active and active[-1] is submode:
            return submode

        if (module.accepts_target and submode.needs_target
                and self.target() is None):
            await self.choose_target()

        self.push(SUBMODE, name, {"args": {}})
        return submode

    def set_argument(self, name, value):
        layer = self._writable_submode_layer()
        submode = self.submode_of(layer)
        if name not in submode.arguments:
            raise CommandError(
                "%s has no argument %r" % (submode.name, name),
                hint=_unknown_argument_hint(name, submode))
        layer.data["args"][name] = value
        return value

    def unset_argument(self, name):
        layer = self._writable_submode_layer()
        submode = self.submode_of(layer)
        if name not in submode.arguments:
            raise CommandError(
                "%s has no argument %r" % (submode.name, name),
                hint=_unknown_argument_hint(name, submode))
        stored = layer.data["args"]
        had = name in stored
        stored.pop(name, None)
        return (had, submode.arguments[name].default)

    def _writable_submode_layer(self):
        layer = self.submode_layer()
        if layer is None:
            module = self.active_module()
            if module is None:
                raise CommandError("no active module",
                                   hint="load <module> first")
            raise CommandError("no submodule active",
                               hint="`use <submodule>` first")
        return layer

    def exit(self):
        if not self.layers:
            return False
        layer = self.layers.pop()
        if layer.kind == SUBMODE:
            submode = self.submode_of(layer)
            if submode is not None and submode.on_exit is not None:
                submode.on_exit(self)
            self.running.discard(layer.value)
        return True

    async def run_submode(self):
        layer = self.submode_layer()
        if layer is None:
            if self.active_module() is None:
                raise CommandError("nothing to run", hint="`load <module>` first")
            raise CommandError("no submodule active",
                               hint="`use <submodule>` first")
        submode = self.submode_of(layer)
        if submode is None:
            raise CommandError("no submodule active",
                               hint="`use <submodule>` first")
        if submode.name in self.running:
            raise CommandError("%s is already running" % submode.name,
                               hint="`exit` the submodule to stop it")
        if submode.on_run is None:
            raise CommandError("%s has nothing to run" % submode.name)

        module = self.active_module()
        requires = module.requires if submode.requires is None else submode.requires
        missing = missing_tools(requires)
        if missing:
            raise CommandError(
                "%s needs %s, which is not on PATH"
                % (submode.name, ", ".join(missing)))

        values = submode.values(layer.data["args"])
        self.running.add(submode.name)
        try:
            self.work[submode.name] = await submode.on_run(self, values)
        except BaseException:
            self.running.discard(submode.name)
            self.work.pop(submode.name, None)
            raise
        return submode

    def show_state(self):
        module = self.active_module()
        if module is None:
            self.show("no module active")
            return

        target = self.target()
        self.show("target -> %s" % (target if target else "(unset)"))

        submode = self.active_submode()
        if submode is None:
            if module.submodes:
                self.show("no submodule active; `use <submodule>` to enter one")
            return
        if not submode.arguments:
            self.show("(%s declares no arguments)" % submode.name)
            return

        stored = self.arguments()
        for name, spec in submode.arguments.items():
            if name in stored:
                self.show("%s -> %s" % (name, stored[name]))
            elif spec.default is not None:
                self.show("%s -> %s (default)" % (name, spec.default))
            else:
                self.show("%s -> (unset)" % name)

    async def require_target(self):
        target = self.target()
        if target is not None:
            return target
        return await self.choose_target()

    async def choose_target(self):
        module = self.active_module()
        if module is None:
            raise CommandError("no active module", hint="`load <module>` first")
        options = module.menu_options()
        if not options:
            raise _empty_target(module)

        self.show("%s: choose a target" % module.name)
        for number, option in enumerate(options, 1):
            self.show("  %d) %s" % (number, option))
        try:
            answer = (await self.read_line("choose a target> ")).strip()
        except (EOFError, KeyboardInterrupt):
            raise CommandError("no target chosen")
        if not answer:
            raise CommandError("no target chosen")
        if not answer.isdigit():
            raise CommandError("not a number: %r" % answer)
        index = int(answer)
        if not 1 <= index <= len(options):
            raise CommandError("choose 1 to %d" % len(options))
        return self.set_target(str(options[index - 1]))

    def requires_for(self, handler):
        if handler.requires is not None:
            return handler.requires
        module = self.active_module()
        return module.requires if module is not None else ()

    async def dispatch(self, line):
        stripped = line.strip()
        if not stripped:
            return

        if stripped.startswith(":"):
            return await self.run_special(stripped)

        name, _, args = stripped.partition(" ")
        args = args.strip()

        handler = GLOBALS.get(name)
        if handler is not None:
            check_verb_layer(self, name)
            return await handler(self, args)
        module_entry = resolve_module(name)
        if module_entry is not None:
            check_verb_layer(self, "load")
            if args:
                self.show("%s takes no argument; ignoring %r" % (name, args))
            self.enter_module(name)
            return

        module = self.active_module()
        if module is not None:
            handler = module.commands.get(name)
            if handler is not None:
                if args:
                    raise CommandError(
                        "command %r takes no arguments" % handler.name,
                        hint="configuration belongs to a submodule: "
                             "`use <submodule>` then `set <name>=<value>`")
                return await self.run_handler(handler)
            if module.on_plain is not None:
                return await module.on_plain(self, stripped)

        raise CommandError("unknown command %r" % name)

    async def run_handler(self, handler):
        missing = missing_tools(self.requires_for(handler))
        if missing:
            raise CommandError(
                "command %r needs %s, which is not on PATH"
                % (handler.name, ", ".join(missing)))
        await handler.run(self)

    async def run_special(self, stripped):
        name, _, args = stripped[1:].partition(" ")
        name = name.strip()
        args = args.strip()
        handler = SPECIALS.get(name)
        if handler is None:
            raise CommandError("unknown special command ':%s'" % name,
                               hint=_colon_hint(name))
        return await handler(self, args)

    async def read_line(self, prompt):
        drawn_here = not self.read_draws_prompt
        rule = "" if drawn_here else self.frame()
        if rule:
            rule = self.console.paint(rule, GRAY)

        if drawn_here:
            self.show(prompt, end="")
        elif rule:
            self.show(rule)
        try:
            return await self.read(prompt)
        finally:
            if drawn_here:
                self.show("")
            elif rule:
                self.show(rule)

    async def run(self):
        while True:
            try:
                line = await self.read_line(self.prompt())
            except EOFError:
                break
            except KeyboardInterrupt:
                self.show("")
                continue

            if not line.strip():
                continue

            if self.buffer is not None:
                self.buffer.record("> " + line.strip())

            self.console.take_written()

            try:
                await self.dispatch(line)
            except Quit:
                break
            except CommandError as exc:
                self.report("error: %s" % exc.message)
                if exc.hint:
                    self.report("hint: %s" % exc.hint)
            except BrokenPipeError:
                raise
            except Exception as exc:
                self.report("error: %s: %s" % (type(exc).__name__, exc))

            if self.console.take_written():
                self.show("")
        self.show("")


def _interrupt(signum, frame):
    if keys.swallowing_ctrl_c():
        return
    raise KeyboardInterrupt


def install_ctrl_c():
    signal.signal(signal.SIGINT, _interrupt)


def _painted_prompt(prompt):
    title, separator, rest = prompt.rpartition(">")
    if not separator:
        return prompt
    return colorize(title) + separator + rest


def default_reader(stream=None):
    stream = sys.stdout if stream is None else stream
    try:
        is_terminal = bool(stream.isatty())
    except (AttributeError, ValueError):
        is_terminal = False

    if is_terminal:
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.formatted_text import ANSI
        except ImportError:
            async def read_with_input(prompt):
                return await asyncio.to_thread(input, _painted_prompt(prompt))
            return read_with_input, True

        ptk = PromptSession(key_bindings=keys.prompt_bindings())

        async def read_with_ptk(prompt):
            return await ptk.prompt_async(ANSI(_painted_prompt(prompt)))
        return read_with_ptk, True

    async def read_plain(_prompt):
        return await asyncio.to_thread(input, "")

    return read_plain, False
