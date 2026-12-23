"""Structured exception hierarchy for usdzgate's strict 0 / 1 / 2 exit contract."""

from __future__ import annotations


class UsdzgateError(Exception):
    """Base exception for all usdzgate errors."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class UnableError(UsdzgateError):
    """Raised when input is invalid, corrupt, unsafe, or output cannot be created (exit 2)."""
