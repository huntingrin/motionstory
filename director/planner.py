"""Assemble the editable timeline.json from a validated brief."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from .errors import DirectorError
from .model import Brief, load_brief, parse_brief
from .timing import allocate


def plan_brief(brief: Brief) -> dict[str, Any]:
    """Return the timeline dictionary for a validated brief."""
    allocation = allocate(brief.beats, brief.duration_s)
    shot_count = len(brief.beats)
    id_width = max(2, len(str(shot_count)))

    shots: list[dict[str, Any]] = []
    cursor_ms = 0
    for i, (beat, duration_ms) in enumerate(zip(brief.beats, allocation.durations_ms)):
        start_s = round(cursor_ms / 1000.0, 3)
        cursor_ms += duration_ms
        end_s = brief.duration_s if i == shot_count - 1 else round(cursor_ms / 1000.0, 3)
        shot: dict[str, Any] = {
            "id": f"shot_{i + 1:0{id_width}d}",
            "start_s": start_s,
            "end_s": end_s,
            "purpose": beat.purpose,
            "title": beat.title,
            "text": beat.text,
            "source_ids": list(beat.source_ids),
            "show_source": beat.show_source,
            "layout": beat.layout,
        }
        if beat.image is not None:
            shot["image"] = beat.image
        if beat.voice is not None:
            shot["voice"] = beat.voice
        if beat.sfx is not None:
            shot["sfx"] = beat.sfx
        shots.append(shot)

    timeline: dict[str, Any] = {
        "title": brief.title,
        "duration_s": brief.duration_s,
        "style": brief.style,
        "direction": brief.direction,
        "sources": [{"id": source.id, "path": source.path} for source in brief.sources],
    }
    if brief.music is not None:
        timeline["music"] = brief.music
    timeline["shots"] = shots
    return timeline


def build_timeline(project_dir: str | Path) -> dict[str, Any]:
    """Load PROJECT/brief.json and return its editable timeline."""
    return plan_brief(load_brief(project_dir))


def build_timeline_from_brief(brief: dict[str, Any], project_dir: str | Path) -> dict[str, Any]:
    """Validate an in-memory brief object against PROJECT and return its timeline."""
    root = Path(project_dir).resolve()
    if not root.is_dir():
        raise DirectorError(f"工程目录不存在或不是目录: {project_dir}")
    return plan_brief(parse_brief(brief, root))


def write_timeline(timeline: dict[str, Any], output_path: str | Path) -> Path:
    """Write timeline.json as UTF-8 JSON without leaving a partial file behind."""
    path = Path(output_path)
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(timeline, ensure_ascii=False, indent=2) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        raise DirectorError(f"无法写入时间线 {path}: {exc}") from exc
    return path
