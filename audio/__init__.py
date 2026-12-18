"""Local audio mixing module for motionstory.

The command entry point is ``python3 -m audio PROJECT OUTPUT_WAV``. It reads
``PROJECT/timeline.json`` and writes a 48 kHz, stereo, 16-bit PCM WAV whose
length follows the timeline exactly.
"""
from __future__ import annotations

from .engine import render_audio
from .errors import AudioError

__all__ = ["AudioError", "render_audio"]
