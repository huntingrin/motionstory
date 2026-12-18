"""Loudness and level measurements backed by FFmpeg ebur128."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np

from .errors import AudioError
from .media import SAMPLE_RATE, ffmpeg_path

_NUMBER = r"[-+]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+|inf)"
_I_RE = re.compile(r"\bI:\s+(" + _NUMBER + r")")
_LRA_RE = re.compile(r"\bLRA:\s+(" + _NUMBER + r")")
_PEAK_RE = re.compile(r"\bPeak:\s+(" + _NUMBER + r")")


def _parse_summary(stderr: str, label: str) -> dict[str, float]:
    if "Summary:" not in stderr:
        raise AudioError(f"{label} 响度测量没有输出 Summary，无法核对电平。")
    summary = stderr.rsplit("Summary:", 1)[-1]
    values: dict[str, float] = {}
    for key, pattern in (("I", _I_RE), ("LRA", _LRA_RE), ("Peak", _PEAK_RE)):
        match = pattern.search(summary)
        if not match:
            raise AudioError(f"{label} 响度测量缺少 {key} 字段。")
        try:
            values[key] = float(match.group(1))
        except ValueError as exc:
            raise AudioError(f"{label} 响度测量字段 {key} 无法解析：{match.group(1)}") from exc
    return {
        "integrated_lufs": values["I"],
        "true_peak_dbtp": values["Peak"],
        "lra_lu": values["LRA"],
    }


def measure_samples(samples: np.ndarray, *, label: str = "混音") -> dict[str, float]:
    """Measure float32 stereo samples as delivered by FFmpeg's EBU R128 filter."""
    raw = np.ascontiguousarray(samples, dtype="<f4").tobytes()
    command = [
        ffmpeg_path(), "-v", "info", "-nostats", "-f", "f32le", "-ac", "2",
        "-ar", str(SAMPLE_RATE), "-i", "-", "-af", "ebur128=peak=true", "-f", "null", "-",
    ]
    try:
        completed = subprocess.run(command, input=raw, capture_output=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise AudioError(f"{label} 响度测量超时。") from exc
    except OSError as exc:
        raise AudioError(f"{label} 无法调用 ffmpeg 测量响度：{exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()[-900:]
        raise AudioError(f"{label} 响度测量失败：{detail or 'ffmpeg 退出码非零'}")
    return _parse_summary(completed.stderr.decode("utf-8", "replace"), label)


def measure_file(path: Path, *, label: str = "输出 WAV") -> dict[str, float]:
    """Measure the actual WAV file on disk, not just the in-memory mix."""
    command = [
        ffmpeg_path(), "-v", "info", "-nostats", "-nostdin", "-i", str(path),
        "-af", "ebur128=peak=true", "-f", "null", "-",
    ]
    try:
        completed = subprocess.run(command, capture_output=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise AudioError(f"{label} 响度测量超时：{path}") from exc
    except OSError as exc:
        raise AudioError(f"{label} 无法调用 ffmpeg 测量响度：{exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()[-900:]
        raise AudioError(f"{label} 响度测量失败：{path}（{detail or 'ffmpeg 退出码非零'}）")
    return _parse_summary(completed.stderr.decode("utf-8", "replace"), label)


def rms_db(samples: np.ndarray) -> float:
    if samples.size == 0:
        return -200.0
    value = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)) + 1e-20))
    return float(20.0 * np.log10(value))


def clip_loudness(samples: np.ndarray) -> float | None:
    """Integrated LUFS, with a BS.1770-style energy fallback for clips under 0.4 s."""
    if not np.any(samples):
        return None
    measured = measure_samples(samples, label="片段")["integrated_lufs"]
    if measured <= -69.0 or not np.isfinite(measured):
        energy = float(np.mean(np.sum(np.square(samples, dtype=np.float64), axis=1)))
        if energy <= 0:
            return None
        return float(-0.691 + 10.0 * np.log10(energy))
    return float(measured)


def finite_or_none(value: float | None) -> float | None:
    if value is None:
        return None
    return float(value) if np.isfinite(value) else None
