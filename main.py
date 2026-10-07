"""iotsec.tools - thin entrypoint (NOTES-SIMPLE.txt section 7)."""

from __future__ import annotations

import asyncio
import os
import sys

from iotsec import banner
from iotsec.buffer import OutputBuffer
from iotsec.config import Config
from iotsec.console import Console
from iotsec.core import Session, install_ctrl_c
from iotsec.loader import load_modules

USAGE = """usage: iotsec.tools [--help]

  iotsec.tools is a REPL; it deliberately has no one-shot flags yet.
  Start it, then type `load <module>`. At any point, `help` lists what is
  valid where you are standing, and `exit` leaves one layer - or quits, at
  the main prompt. Neither takes a colon; nothing does.

  `--help` is the only flag, and it is handled on its own in main().

targets are read from the mounted workspace, and are not configurable:
  /workspace/firmwares   what the firmware target menu lists
  /workspace/binaries    what the binary target menu lists

settings are read from config.json and changed at the prompt:
  config                 show every setting and its value
  config <name>=<value>  change one; it is written back
  config <name>=         clear it here, so the default applies again

  /app/config.defaults.json  the global default, baked into the image; read
                             first, and never written
  /workspace/config.json     the mounted workspace's own; wins over it key by
                             key, and is where a change is written - so settings
                             follow the directory given to `run.sh --dir`

  model, api_base, temperature, system_prompt are the settings. The buffer and
  `:sum` budgets are NOT settings: they size a structure built at startup.

the API key is the one environment variable left:
  IOTSEC_API_KEY         provider key, forwarded from .env by run.sh

no LLM setting has a default: an unset model or a missing key is reported, and
the rest of the tool keeps working."""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)

    config = Config.load()
    console = Console(buffer=OutputBuffer())
    session = Session(config, console)

    for problem in config.problems:
        console.print("config: %s" % problem)

    modules, failures = load_modules()
    for name, error in failures:
        _report_module_failure(name, error)

    try:
        if "-h" in argv or "--help" in argv:
            console.show(USAGE)
            return 0

        _greeting(console, config, modules)

        for argument in argv:
            if argument not in ("-h", "--help"):
                console.show("ignoring argument %r: this is a REPL, not a "
                             "one-shot command" % argument)

        install_ctrl_c()
        asyncio.run(session.run())
        console.show("")
    except KeyboardInterrupt:
        pass
    except BrokenPipeError:
        _silence_stdout()
    return 0


GREETING_LABEL = 7


def _row(label, value):
    return "%s [ %s ]" % (label.ljust(GREETING_LABEL), value)


def _llm_row(config):
    model = config.model
    missing = config.llm_missing()
    if not missing:
        return _row("LLM", model)
    notice = ("%s %s not set; `chat`, `:sum` and `:ask` will report this"
              % (", ".join(missing),
                 "is" if len(missing) == 1 else "are"))
    return _row("LLM", "%s; %s" % (model, notice) if model else notice)


def _greeting(console, config, modules):
    if banner.should_show(console.stream):
        console.show(console.paint(banner.render()))
        console.show(banner.TAGLINE)
    else:
        console.show("iotsec.tools")

    console.show(_row("modules", "  ".join(module.prompt_name
                                           for module in modules)
                      or "none loaded"))

    console.show(_llm_row(config))

    console.show(_row("start", "try `help`,"
                               " `load <module>`, or directly invoke with `<module>` - eg."
                               " `firmware`"))

    console.show("")


def _silence_stdout():
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, AttributeError, ValueError):
        pass


def _report_module_failure(name, error):
    sys.stderr.write("could not load module %s: %s: %s\n"
                     % (name, type(error).__name__, error))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
