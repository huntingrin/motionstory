"""motionstory director: editable brief -> editable timeline.json.

The CLI owns confirmation records. This module only reads a filled
PROJECT/brief.json, validates fields, sources, assets and pacing, and emits a
timeline that visual and audio can consume independently.
"""

from .errors import DirectorError
from .model import Beat, Brief, Source, load_brief, parse_brief
from .planner import build_timeline, build_timeline_from_brief, plan_brief, write_timeline
from .timing import allocate, beat_floor, read_seconds, reading_units

__all__ = [
    "Beat",
    "Brief",
    "DirectorError",
    "Source",
    "allocate",
    "beat_floor",
    "build_timeline",
    "build_timeline_from_brief",
    "load_brief",
    "parse_brief",
    "plan_brief",
    "read_seconds",
    "reading_units",
    "write_timeline",
]
