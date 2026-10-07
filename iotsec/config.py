"""The live settings: "config.json", changed at runtime by the "config" command (NOTES-SIMPLE.txt section 6)."""

from __future__ import annotations

import json
import os

from .paths import app_dir, workspace_dir

API_KEY_VARIABLE = "IOTSEC_API_KEY"

APP_CONFIG = app_dir("config.defaults.json")
WORKSPACE_CONFIG = workspace_dir("config.json")
DEFAULT_PATHS = (APP_CONFIG, WORKSPACE_CONFIG)


def _text(raw):
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _number(raw):
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError("expected a number, got %r" % text)


REMEDIES = {
    "model": "`config model=<name>`",
    API_KEY_VARIABLE: "IOTSEC_API_KEY in `.env`",
}

SETTINGS = {
    "model": (_text, "provider/model, e.g. anthropic/claude-sonnet-5-5"),
    "api_base": (_text, "endpoint override; unset uses the provider's"),
    "temperature": (_number, "sampling temperature; unset uses the provider's"),
    "system_prompt": (_text, "prepended to every conversation"),
}


def _read(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError:
        return {}, []
    except (OSError, ValueError) as exc:
        return {}, ["%s: %s (ignored)" % (path, exc)]

    if not isinstance(raw, dict):
        return {}, ["%s: expected a JSON object (ignored)" % path]
    return raw, []


class Config:
    def __init__(self, values=None, env=None, paths=()):
        env = os.environ if env is None else env
        self.paths = tuple(paths)
        self.writable = self.paths[-1] if self.paths else None
        self.problems = []
        self.overridden = {name for name in (values or {}) if name in SETTINGS}
        self.inherited = {}

        self.api_key = _text(env.get(API_KEY_VARIABLE))

        for name in SETTINGS:
            setattr(self, name, None)
        for name, raw in (values or {}).items():
            if name not in SETTINGS:
                self.problems.append("unknown setting %r (ignored)" % name)
                continue
            try:
                setattr(self, name, SETTINGS[name][0](raw))
            except ValueError as exc:
                self.problems.append("%s: %s (ignored)" % (name, exc))

    @classmethod
    def load(cls, env=None, paths=DEFAULT_PATHS):
        merged = {}
        inherited_raw = {}
        problems = []
        overridden = set()
        for position, path in enumerate(paths):
            values, why = _read(path)
            problems.extend(why)
            if position == len(paths) - 1:
                overridden = {name for name in values if name in SETTINGS}
            else:
                inherited_raw.update(values)
            merged.update(values)

        config = cls(values=merged, env=env, paths=paths)
        config.problems = problems + config.problems
        config.overridden = overridden
        defaults = cls(values=inherited_raw, env={})
        config.inherited = {name: getattr(defaults, name) for name in SETTINGS
                            if getattr(defaults, name) is not None}
        return config

    def get(self, name):
        if name not in SETTINGS:
            raise KeyError(name)
        return getattr(self, name)

    def values(self):
        return {name: getattr(self, name) for name in SETTINGS}

    def set(self, name, value):
        if name not in SETTINGS:
            raise ValueError("unknown setting %r" % name)
        coerced = SETTINGS[name][0](value)
        if coerced is None:
            self.overridden.discard(name)
            coerced = self.inherited.get(name)
        else:
            self.overridden.add(name)
        setattr(self, name, coerced)
        return coerced

    def is_inherited(self, name):
        if name not in SETTINGS:
            raise KeyError(name)
        return name not in self.overridden and name in self.inherited

    def save(self):
        if self.writable is None:
            raise OSError("this config has no file to write to")
        directory = os.path.dirname(self.writable)
        if directory:
            os.makedirs(directory, exist_ok=True)
        settings = {name: self.get(name) for name in SETTINGS
                    if name in self.overridden}
        with open(self.writable, "w", encoding="utf-8") as handle:
            json.dump(settings, handle, indent=2)
            handle.write("\n")
        return self.writable

    def llm_missing(self):
        pairs = (("model", self.model), (API_KEY_VARIABLE, self.api_key))
        return tuple(name for name, value in pairs if not value)

    def llm_remedy(self):
        return tuple(REMEDIES[name] for name in self.llm_missing())

    def __repr__(self):
        return "<Config model=%r>" % (self.model,)
