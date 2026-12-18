"""Measure the real duration of a local narration audio file.

`beat.voice` is a relative path to an audio file (the CLI schema validates it
the same way and the audio module decodes it with FFmpeg). Director therefore
reads the actual media duration instead of counting characters in the path.
Standard PCM WAV is measured directly from its sample frames with `wave`;
other formats and non-standard WAV use local ffprobe, matching the formats the
local FFmpeg/audio module can decode.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

FFPROBE_TIMEOUT_S = 30.0


class AudioDurationError(Exception):
    """The local voice file has no readable audio duration."""


def _positive_number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _probe_with_ffprobe(ffprobe: str, path: Path) -> float:
    command = [
        ffprobe,
        "-v", "error",
        "-of", "json",
        "-show_entries", "format=duration:stream=codec_type,duration",
        str(path),
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioDurationError("ffprobe 读取音频超时") from exc
    except OSError as exc:
        raise AudioDurationError(f"无法启动 ffprobe：{exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-300:]
        raise AudioDurationError(f"ffprobe 无法读取音频：{detail or f'退出码 {completed.returncode}'}")
    try:
        data = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise AudioDurationError("ffprobe 输出不是有效 JSON") from exc
    if not isinstance(data, dict):
        raise AudioDurationError("ffprobe 输出结构无效")
    streams = data.get("streams") if isinstance(data.get("streams"), list) else []
    audio_streams = [stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"]
    if not audio_streams:
        raise AudioDurationError("文件中没有可用音频流")
    container = data.get("format") if isinstance(data.get("format"), dict) else {}
    duration = _positive_number(container.get("duration"))
    if duration is None:
        candidates = [
            value
            for stream in audio_streams
            if (value := _positive_number(stream.get("duration"))) is not None
        ]
        if candidates:
            duration = max(candidates)
    if duration is None:
        raise AudioDurationError("ffprobe 未报告有效音频时长")
    return duration


def _wav_duration(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
    except (wave.Error, OSError, EOFError) as exc:
        raise AudioDurationError(f"不是标准 WAV 音频：{exc}") from exc
    if frames <= 0 or rate <= 0:
        raise AudioDurationError("WAV 音频为空或采样率无效")
    return frames / rate


def measure_audio_duration_s(path: Path) -> float:
    """Return the positive duration in seconds of a local audio file."""
    try:
        return _wav_duration(path)
    except AudioDurationError as wav_exc:
        wav_error = wav_exc
    ffprobe = shutil.which("ffprobe")
    if ffprobe is not None:
        return _probe_with_ffprobe(ffprobe, path)
    raise AudioDurationError(f"未找到 ffprobe，且无法按标准 WAV 读取：{wav_error}") from wav_error
