"""Module discovery (NOTES-SIMPLE.txt section 4)."""

from __future__ import annotations

import importlib
import pkgutil

SKIP_PREFIX = "_"


def load_modules(package="iotsec.modules", on_error=None):
    from .core import registered_modules

    pkg = importlib.import_module(package)
    before = list(registered_modules())
    failures = []

    for info in sorted(pkgutil.iter_modules(pkg.__path__),
                       key=lambda entry: entry.name):
        if info.name.startswith(SKIP_PREFIX):
            continue
        try:
            importlib.import_module("%s.%s" % (package, info.name))
        except Exception as exc:
            failures.append((info.name, exc))
            if on_error is not None:
                on_error(info.name, exc)

    modules = [module for module in registered_modules() if module not in before]
    return modules, failures
