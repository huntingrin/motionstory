"""Test double for python3 -m visual in isolated CLI tests.

This is not the production visual module. It synthesizes a real silent H.264
clip with local FFmpeg from timeline.duration_s.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    project = Path(sys.argv[1])
    output = Path(sys.argv[2])
    marker = project / ".visual-double-calls"
    marker.write_text((marker.read_text(encoding="utf-8") if marker.exists() else "") + "called\n", encoding="utf-8")
    if os.environ.get("DOUBLE_VISUAL_FAIL"):
        print("visual double forced failure", file=sys.stderr)
        return 3
    if os.environ.get("DOUBLE_VISUAL_NO_OUTPUT"):
        return 0
    timeline = json.loads((project / "timeline.json").read_text(encoding="utf-8"))
    duration = float(os.environ.get("DOUBLE_VISUAL_DURATION", timeline["duration_s"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        shutil.which("ffmpeg") or "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x3366cc:s=160x90:r=10:d={duration:.3f}",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-movflags",
        "+faststart",
        str(output),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        print(completed.stderr, file=sys.stderr)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
