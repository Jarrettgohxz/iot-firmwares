"""The two roots the tool is pinned to. Neither is configurable, and that is the point."""

from __future__ import annotations

import os

APP = "/app"

WORKSPACE = "/workspace"


def app_dir(name):
    return os.path.join(APP, name)


def workspace_dir(name):
    return os.path.join(WORKSPACE, name)
