"""Test double for python3 -m audio in isolated CLI tests.

This is not the production audio module. It synthesizes a real 48 kHz stereo
PCM WAV tone with local FFmpeg from timeline.duration_s.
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
    marker = project / ".audio-double-calls"
    marker.write_text((marker.read_text(encoding="utf-8") if marker.exists() else "") + "called\n", encoding="utf-8")
    if os.environ.get("DOUBLE_AUDIO_FAIL"):
        print("audio double forced failure", file=sys.stderr)
        return 4
    if os.environ.get("DOUBLE_AUDIO_NO_OUTPUT"):
        return 0
    timeline = json.loads((project / "timeline.json").read_text(encoding="utf-8"))
    duration = float(os.environ.get("DOUBLE_AUDIO_DURATION", timeline["duration_s"]))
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
        f"sine=frequency=440:sample_rate=48000:duration={duration:.3f}",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(output),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        print(completed.stderr, file=sys.stderr)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
