"""User-correctable errors raised by the director."""

from __future__ import annotations

from collections.abc import Iterable


class DirectorError(Exception):
    """One or more actionable problems with the brief or the requested cut."""

    def __init__(self, issues: str | Iterable[str]) -> None:
        if isinstance(issues, str):
            issues = [issues]
        self.issues = tuple(issues)
        super().__init__("\n".join(self.issues))
