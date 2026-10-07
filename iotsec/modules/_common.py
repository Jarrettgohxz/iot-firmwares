"""Shared helpers for module files. Not a module: the loader skips "_"-prefixed names."""

from __future__ import annotations

import os
import subprocess

from ..console import GRAY
from ..core import CommandError, Stub

TARGET_TIMEOUT = 300


def stub(name, detail=""):
    async def handler(session):
        raise Stub(name, detail)
    return handler


def run_tool(session, argv, cwd=None, timeout=TARGET_TIMEOUT):
    session.print(session.console.paint("$ " + " ".join(argv), GRAY))

    try:
        completed = subprocess.run(
            argv, cwd=cwd, timeout=timeout, text=True, errors="replace",
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except FileNotFoundError:
        raise CommandError("%s is not installed" % argv[0])
    except subprocess.TimeoutExpired:
        raise CommandError("%s timed out after %ds" % (argv[0], timeout))
    except OSError as exc:
        raise CommandError("could not run %s: %s" % (argv[0], exc))

    output = (completed.stdout or "").rstrip("\n")

    if output:
        session.print(output)
    if completed.returncode != 0:
        session.print("(exit %d)" % completed.returncode)

    return completed.returncode


def require_file(value):
    if not os.path.exists(value):
        raise CommandError("target not found: %s" % value)
    if not os.path.isfile(value):
        raise CommandError("target must be a file: %s" % value)
    if not os.access(value, os.R_OK):
        raise CommandError("target is not readable: %s" % value)
    return value


def file_targets(directory, suffixes=()):
    def provider():
        if not os.path.isdir(directory):
            return []
        found = []
        for entry in sorted(os.listdir(directory)):
            if suffixes and not entry.endswith(tuple(suffixes)):
                continue
            path = os.path.join(directory, entry)
            if os.path.isfile(path):
                found.append(path)
        return found

    provider.directory = directory
    provider.suffixes = tuple(suffixes)
    return provider


def shell_executable():
    return os.environ.get("SHELL") or "/bin/bash"
