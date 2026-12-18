"""Error type for actionable audio failures."""


class AudioError(Exception):
    """A problem the caller can fix, such as a missing asset or overflow."""
