"""Test double for python3 -m director in isolated CLI tests.

This is not the production director module. It turns brief.beats into a valid
timeline following the file contract so tests can exercise the CLI boundary.
"""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path


def main() -> int:
    project = Path(sys.argv[1])
    output = Path(sys.argv[2])
    calls = project / ".director-double-calls"
    calls.write_text((calls.read_text(encoding="utf-8") if calls.exists() else "") + "called\n", encoding="utf-8")
    if os.environ.get("DOUBLE_DIRECTOR_FAIL"):
        print("director double forced failure", file=sys.stderr)
        return 7
    if os.environ.get("DOUBLE_DIRECTOR_NO_OUTPUT"):
        return 0
    if os.environ.get("DOUBLE_DIRECTOR_INVALID_JSON"):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("{", encoding="utf-8")
        return 0
    brief = json.loads((project / "brief.json").read_text(encoding="utf-8"))
    duration = float(os.environ.get("DOUBLE_DIRECTOR_DURATION", brief["duration_s"]))
    beats = brief["beats"]
    weights = [float(beat["weight"]) for beat in beats]
    total = sum(weights)
    shots = []
    cumulative = 0.0
    boundaries = [0.0]
    for weight in weights:
        cumulative += weight
        boundaries.append(round(duration * cumulative / total, 3))
    boundaries[-1] = duration
    for index, beat in enumerate(beats):
        shot = {
            "id": f"s{index + 1:02d}",
            "start_s": boundaries[index],
            "end_s": boundaries[index + 1],
            "purpose": beat["purpose"],
            "title": beat["title"],
            "text": beat["text"],
            "source_ids": list(beat["source_ids"]),
            "show_source": beat["show_source"],
            "layout": beat["layout"],
        }
        for key in ("image", "voice", "sfx"):
            if key in beat:
                shot[key] = beat[key]
        shots.append(shot)
    timeline = {
        "title": brief["title"],
        "duration_s": duration,
        "style": brief["style"],
        "direction": brief["direction"],
        "sources": copy.deepcopy(brief["sources"]),
    }
    if "music" in brief:
        timeline["music"] = brief["music"]
    timeline["shots"] = shots
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
