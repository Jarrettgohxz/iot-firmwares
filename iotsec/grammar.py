"""The grammar, stated once: the layer names, the verb table, and the rules read from it (NOTES-SIMPLE.txt section 2)."""

from __future__ import annotations

from .errors import CommandError


MAX_LAYERS = 8

MODULE = "module"
SUBMODE = "submode"


MAIN = "main"


VERBS = {
    "load":   ((MAIN, MODULE), "load [<module>]",
               "enter a module"),
    "target": ((MODULE,), "target [<value>|unset]",
               "choose the module's target"),
    "use":    ((MODULE,), "use <submodule>",
               "enter a submodule of the current module"),
    "set":    ((SUBMODE,), "set <name>=<value>",
               "set a declared submodule argument"),
    "unset":  ((SUBMODE,), "unset <name>",
               "clear an argument, restoring its default"),
    "run":    ((SUBMODE,), "run",
               "start the active submodule with the current arguments"),
    "show":   ((MODULE, SUBMODE), "show",
               "print the target and the arguments"),
}

SESSION_VERBS = (
    ("config [<name>=<value>]", "show or change a global setting"),
    ("context", "show the recent output :sum reads"),
    ("clear", "clear the screen and the :sum buffer"),
    ("exit", "leave one layer, or quit from main prompt"),
    ("help", "show help menu"),
)

HELP_COLUMN = 24


def verbs_at(layer):
    return [(spelling, text) for layers, spelling, text in VERBS.values()
            if layer in layers]


def layer_name(session):
    if session.active_module() is None:
        return MAIN
    return SUBMODE if session.submode_layer() is not None else MODULE


def layer_hint(here, allowed):
    if here == MAIN:
        return "`load <module>` first"
    if MAIN in allowed:
        return "`exit` the submodule first"
    if here == MODULE:
        return "`use <submodule>` first"
    return "`exit` the submodule first"


def check_verb_layer(session, verb):
    entry = VERBS.get(verb)
    if entry is None:
        return
    layers = entry[0]
    here = layer_name(session)
    if here in layers:
        return
    raise CommandError("%s is not valid here" % verb,
                       hint=layer_hint(here, layers))


GLOBAL_NAMES = frozenset(VERBS) | frozenset(
    spelling.split()[0] for spelling, _ in SESSION_VERBS)
