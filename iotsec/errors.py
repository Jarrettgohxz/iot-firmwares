"""The vocabulary of refusal: every way the tool says no (NOTES-SIMPLE.txt section 11)."""

from __future__ import annotations


class CommandError(Exception):
    def __init__(self, message, hint=None):
        super().__init__(message)
        self.message = message
        self.hint = hint


class RegistrationError(CommandError):
    pass


class Stub(CommandError):
    def __init__(self, name, detail=""):
        message = "not implemented yet: %s" % name
        if detail:
            message += " (%s)" % detail
        super().__init__(message)


class Quit(Exception):
    pass
