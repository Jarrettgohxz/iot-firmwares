"""The ASCII banner shown at startup (NOTES-SIMPLE.txt section 7)."""

from __future__ import annotations

import sys

ART = r"""
 _       _                     _              _     
(_) ___ | |_ ___  ___  ___    | |_ ___   ___ | | ___ 
| |/ _ \| __/ __|/ _ \/ __|   | __/ _ \ / _ \| |/ __|
| | (_) | |_\__ \  __/ (__  _ | || (_) | (_) | |\__ \
|_|\___/ \__|___/\___|\___|(_) \__\___/ \___/|_||___/
"""

TAGLINE = """
-----------------------------------------------\n\
IoT Security Research Framework (v1.0.0-dev)\n\
by Jarrettgxz (@jarrettgxz on YT/Insta/TikTok)\n\
-----------------------------------------------
"""


def render():
    return ART.strip("\n")


def should_show(stream=None):
    stream = sys.stdout if stream is None else stream
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False
