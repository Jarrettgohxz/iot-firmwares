"""What a module file declares: the objects it builds, and the registry they go into (NOTES-SIMPLE.txt sections 4 and 11)."""

from __future__ import annotations

import shutil

from .errors import RegistrationError
from .grammar import GLOBAL_NAMES


_TOOLS = {}


def tool_available(name):
    if name not in _TOOLS:
        _TOOLS[name] = shutil.which(name)
    return _TOOLS[name] is not None


def missing_tools(names):
    return tuple(name for name in names if not tool_available(name))


def reset_tool_cache():
    _TOOLS.clear()


class Handler:
    __slots__ = ("name", "help", "run", "requires")

    def __init__(self, name, help, run, requires=None):
        self.name = name
        self.help = help
        self.run = run
        self.requires = None if requires is None else tuple(requires)

    def __repr__(self):
        return "<Handler %s>" % self.name


class Argument:
    __slots__ = ("name", "default", "help")

    def __init__(self, name, default=None, help=""):
        self.name = name
        self.default = default
        self.help = help

    def __repr__(self):
        return "<Argument %s>" % self.name


RESERVED_ARGUMENT = "target"


def _check_argument_name(name):
    if name == RESERVED_ARGUMENT:
        raise RegistrationError(
            "%r is reserved: the target is module state with its own verb, "
            "not a submodule argument" % name)


def _argument_table(arguments):
    table = {}
    for entry in arguments:
        if isinstance(entry, Argument):
            spec = entry
        elif isinstance(entry, str):
            spec = Argument(entry)
        else:
            spec = Argument(*entry)
        _check_argument_name(spec.name)
        table[spec.name] = spec
    return table


def argument_hint(submode):
    if submode is None:
        return "no submodule active; `use <submodule>` first"
    if not submode.arguments:
        return "%s declares no arguments" % submode.name
    return "arguments: %s" % ", ".join(submode.arguments)


def _unknown_argument_hint(name, submode):
    if name == RESERVED_ARGUMENT:
        return ("the target is not an argument; use `target <value>`")
    return argument_hint(submode)


def _set_example(submode):
    if submode is None:
        return "set <name>=<value>"
    if submode.set_example:
        return submode.set_example
    name = next(iter(submode.arguments), None)
    return "set %s=<value>" % name if name else "set <name>=<value>"


class Submode:
    __slots__ = ("name", "description", "on_exit",
                 "arguments", "on_run", "requires", "needs_target",
                 "set_example")

    def __init__(self, name, description="", on_exit=None,
                 arguments=(), on_run=None, requires=None, needs_target=True,
                 set_example=None):
        self.name = name
        self.description = description
        self.on_exit = on_exit
        self.needs_target = needs_target
        self.arguments = _argument_table(arguments)
        self.on_run = on_run
        self.requires = None if requires is None else tuple(requires)
        self.set_example = set_example

    def argument(self, name, default=None, help=""):
        _check_argument_name(name)
        spec = Argument(name, default, help)
        self.arguments[name] = spec
        return spec

    def values(self, stored):
        return {name: stored.get(name, spec.default)
                for name, spec in self.arguments.items()}

    def __repr__(self):
        return "<Submode %s>" % self.name


class Module:
    def __init__(self, name, aliases=(), prompt_name=None, description="",
                 accepts_target=False, target_provider=None,
                 validate_target=None, requires=(), commands=None,
                 on_plain=None, submodes=None, prompt_frame=False):
        self.name = name
        self.aliases = tuple(aliases)
        self.prompt_name = prompt_name or name
        self.description = description
        self.accepts_target = accepts_target
        self.prompt_frame = prompt_frame
        self.target_provider = target_provider
        self.validate_target = validate_target
        self.requires = tuple(requires)
        self.commands = {} if commands is None else dict(commands)
        self.on_plain = on_plain
        self.submodes = {} if submodes is None else dict(submodes)

    def command(self, name, help="", requires=None):
        def decorate(handler):
            self.commands[name] = Handler(name, help, handler, requires)
            return handler
        return decorate

    def menu_options(self):
        provider = self.target_provider
        if provider is None:
            return []
        return list(provider() if callable(provider) else provider)

    def __repr__(self):
        return "<Module %s>" % self.name


_REGISTRY = {}


def register_module(module, replace=False):
    names = (module.name,) + module.aliases
    for name in names:
        if name in GLOBAL_NAMES:
            raise RegistrationError(
                "module name %r is a global command; dispatch would never "
                "reach the module" % name)
        existing = _REGISTRY.get(name)
        if existing is not None and existing is not module and not replace:
            raise RegistrationError(
                "module name %r is already registered by %r"
                % (name, existing.name))
    for name in names:
        _REGISTRY[name] = module
    return module


def resolve_module(name):
    return _REGISTRY.get(name)


def registered_modules():
    seen = []
    for module in _REGISTRY.values():
        if module not in seen:
            seen.append(module)
    return seen


def module_names():
    return sorted(_REGISTRY)


def clear_registry():
    _REGISTRY.clear()
