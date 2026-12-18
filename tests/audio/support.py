"""Shared self-made assets and real subprocess helpers for audio tests."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
SR = 48000


def fade_edges(samples: np.ndarray, fade_in_s: float = 0.005, fade_out_s: float = 0.01) -> np.ndarray:
    y = samples.copy()
    n = len(y)
    fi = min(int(round(fade_in_s * SR)), n // 4)
    fo = min(int(round(fade_out_s * SR)), n // 4)
    if fi:
        y[:fi] *= np.linspace(0.0, 1.0, fi, dtype=y.dtype)[:, None]
    if fo:
        y[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=y.dtype)[:, None]
    return y


def to_stereo(samples: np.ndarray) -> np.ndarray:
    if samples.ndim == 1:
        return np.repeat(samples[:, None], 2, axis=1)
    return samples


def synth_voice_like(duration_s: float, f0: float = 220.0, amp: float = 0.2, rate: float = 4.2, seed: int = 1) -> np.ndarray:
    """Syllable-like voiced tone with harmonics and a deterministic unique envelope."""
    n = int(round(duration_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    rng = np.random.default_rng(seed)
    phase = float(rng.uniform(0, 2 * np.pi))
    vibrato = 1.0 + 0.008 * np.sin(2 * np.pi * 5.1 * t + phase)
    carrier = (
        0.62 * np.sin(2 * np.pi * f0 * vibrato * t)
        + 0.28 * np.sin(2 * np.pi * 2.0 * f0 * t + 0.4)
        + 0.16 * np.sin(2 * np.pi * 3.0 * f0 * t + 0.9)
        + 0.08 * np.sin(2 * np.pi * 5.0 * f0 * t + 0.2)
    )
    syllables = 0.5 + 0.5 * np.abs(np.sin(2 * np.pi * rate * t + phase))
    envelope = 0.35 + 0.65 * np.clip(syllables, 0.0, 1.0)
    mono = amp * envelope * carrier / 1.1
    stereo = to_stereo(mono.astype(np.float32))
    return fade_edges(stereo, 0.004, 0.012)


def synth_chirp(duration_s: float, f_start: float = 320.0, f_end: float = 760.0, amp: float = 0.25) -> np.ndarray:
    n = int(round(duration_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    f = f_start + (f_end - f_start) * (t / max(duration_s, 1e-9))
    phase = 2 * np.pi * np.cumsum(f) / SR
    # Add a decaying clicky envelope so the onset is unique for placement checks.
    envelope = 0.55 + 0.45 * np.exp(-t * 8.0)
    mono = amp * envelope * np.sin(phase)
    return fade_edges(to_stereo(mono.astype(np.float32)), 0.001, 0.02)


def synth_tone(duration_s: float, freq: float = 1000.0, amp: float = 0.15, channel_mode: str = "both") -> np.ndarray:
    n = int(round(duration_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    mono = amp * np.sin(2 * np.pi * freq * t)
    if channel_mode == "left":
        stereo = np.stack([mono, np.zeros_like(mono)], axis=1)
    elif channel_mode == "right":
        stereo = np.stack([np.zeros_like(mono), mono], axis=1)
    else:
        stereo = to_stereo(mono)
    return fade_edges(stereo.astype(np.float32), 0.01, 0.01)


def synth_music_bed(seconds: float, freqs: tuple[float, ...] = (330.0, 440.0, 587.33), amp: float = 0.11, pulse: float = 2.0) -> np.ndarray:
    """A continuous, speech-band-rich bed with gentle pulsing so loop seams can be inspected."""
    n = int(round(seconds * SR))
    t = np.arange(n, dtype=np.float64) / SR
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    for index, freq in enumerate(freqs):
        pan = 0.25 + 0.5 * index / max(1, len(freqs) - 1)
        tone = np.sin(2 * np.pi * freq * t + 0.3 * index) + 0.3 * np.sin(2 * np.pi * 2 * freq * t + 0.1)
        left += tone * (1 - pan)
        right += tone * pan
    envelope = 0.72 + 0.28 * np.sin(2 * np.pi * pulse * t)
    stereo = amp * envelope[:, None] * np.stack([left, right], axis=1)
    return fade_edges(stereo.astype(np.float32), 0.02, 0.04)


def synth_sfx(duration_s: float = 0.35, freq: float = 1760.0, amp: float = 0.5) -> np.ndarray:
    n = int(round(duration_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    mono = (
        np.sin(2 * np.pi * freq * t) * np.exp(-t * 9.0)
        + 0.45 * np.sin(2 * np.pi * 2.0 * freq * t) * np.exp(-t * 14.0)
        + 0.2 * np.sin(2 * np.pi * 0.5 * freq * t) * np.exp(-t * 6.0)
    )
    mono *= amp * np.clip(t / 0.001, 0.0, 1.0)
    mono *= np.clip((duration_s - t) / 0.01, 0.0, 1.0)
    return to_stereo(mono.astype(np.float32))


def synth_hot_transient(duration_s: float = 3.0) -> np.ndarray:
    """Low-average-level voice with periodic sharp spikes, used to force the limiter."""
    n = int(round(duration_s * SR))
    t = np.arange(n, dtype=np.float64) / SR
    mono = 0.025 * np.sin(2 * np.pi * 310.0 * t)
    for start in (0.15, 0.45, 0.75, 1.05, 1.35, 1.65, 1.95, 2.25, 2.55, 2.85):
        i = int(round(start * SR))
        length = int(0.006 * SR)
        if i + length <= n:
            spike = np.hanning(length) * 0.95 * np.sign(np.sin(2 * np.pi * 700.0 * np.arange(length) / SR))
            mono[i : i + length] += spike
    return fade_edges(to_stereo(mono.astype(np.float32)), 0.002, 0.02)


def write_wav(path: Path, samples: np.ndarray, sample_rate: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    stereo = to_stereo(np.asarray(samples, dtype=np.float32))
    pcm = np.round(np.clip(stereo, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[int, np.ndarray]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise AssertionError(f"expected 16-bit WAV, got sample width {width}")
    data = np.frombuffer(raw, dtype="<i2").reshape(-1, channels).astype(np.float32) / 32767.0
    return rate, data


def build_timeline(
    duration_s: float,
    shots: list[dict[str, Any]],
    *,
    music: str | None = None,
    title: str = "音频自测样例",
    source_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Build a timeline that satisfies the shared motionstory contract plus audio fields."""
    if source_paths is None:
        source_paths = [music] if music else ["assets/note.txt"]
    sources = [{"id": f"src{index + 1}", "path": path} for index, path in enumerate(source_paths)]
    source_ids = [item["id"] for item in sources]
    timeline: dict[str, Any] = {
        "title": title,
        "duration_s": duration_s,
        "style": "自测",
        "direction": "由自制非私有素材驱动",
        "sources": sources,
        "shots": [],
    }
    if music is not None:
        timeline["music"] = music
    for index, raw in enumerate(shots):
        shot: dict[str, Any] = {
            "id": raw.get("id", f"shot{index + 1:02d}"),
            "start_s": raw["start_s"],
            "end_s": raw["end_s"],
            "purpose": raw.get("purpose", "test"),
            "title": raw.get("title", f"镜头 {index + 1}"),
            "text": raw.get("text", "自制测试镜头。"),
            "source_ids": raw.get("source_ids", source_ids),
            "show_source": False,
            "layout": raw.get("layout", "title"),
        }
        if "voice" in raw:
            shot["voice"] = raw["voice"]
        if "sfx" in raw:
            shot["sfx"] = raw["sfx"]
        timeline["shots"].append(shot)
    return timeline


def write_project(
    root: Path,
    timeline: dict[str, Any],
    assets: dict[str, np.ndarray] | None = None,
    extra_files: dict[str, str] | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for rel_path, samples in (assets or {}).items():
        write_wav(root / rel_path, samples)
    for rel_path, text in (extra_files or {}).items():
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (root / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return root


def _env() -> dict[str, str]:
    env = os.environ.copy()
    root = str(REPO_ROOT)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = root if not existing else root + os.pathsep + existing
    return env


def run_audio(project: Path, output: Path, *extra: str, report: Path | None = None) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "audio", str(project), str(output)]
    if report is not None:
        command += ["--report", str(report)]
    command += list(extra)
    return subprocess.run(command, cwd=str(REPO_ROOT), env=_env(), text=True, capture_output=True, timeout=180, check=False)


def run_ffprobe(path: Path) -> dict[str, Any]:
    completed = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
    )
    if completed.returncode != 0:
        raise AssertionError(f"ffprobe failed: {completed.stderr}")
    return json.loads(completed.stdout)


def independent_ebur128(path: Path) -> dict[str, float]:
    completed = subprocess.run(
        ["ffmpeg", "-v", "info", "-nostats", "-nostdin", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        text=True,
        capture_output=True,
        check=False,
        timeout=120,
    )
    if completed.returncode != 0:
        raise AssertionError(f"ebur128 failed: {completed.stderr[-800:]}")
    summary = completed.stderr.rsplit("Summary:", 1)[-1]
    import re

    def grab(key: str) -> float:
        match = re.search(re.escape(key) + r":\s+([-+]?[0-9.]+|[-+]?inf)", summary)
        if not match:
            raise AssertionError(f"missing {key} in ebur128 summary")
        return float(match.group(1))

    return {"integrated_lufs": grab("I"), "true_peak_dbtp": grab("Peak"), "lra_lu": grab("LRA")}


def rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)) + 1e-20))


def rms_db(samples: np.ndarray) -> float:
    return 20.0 * math.log10(rms(samples))


def tone_energy_at(samples: np.ndarray, freq: float, sample_rate: int = SR) -> float:
    """Magnitude of a narrowband complex projection at freq (amplitude, not dB)."""
    if len(samples) == 0:
        return 0.0
    t = np.arange(len(samples), dtype=np.float64) / sample_rate
    window = np.hanning(len(samples))
    mono = samples.mean(axis=1) if samples.ndim == 2 else samples
    projected = np.sum(mono.astype(np.float64) * window * np.exp(-2j * np.pi * freq * t))
    return float(2.0 * abs(projected) / max(1e-9, np.sum(window)))


def best_lag_against_source(output_mono: np.ndarray, source_mono: np.ndarray, expected_start: int, search: int = 2400) -> tuple[int, float]:
    """Find output-vs-source lag near expected_start using normalized correlation on a unique slice."""
    source_len = len(source_mono)
    probe_start = min(int(0.08 * SR), source_len // 4)
    probe_len = min(int(0.35 * SR), source_len - probe_start)
    probe = source_mono[probe_start : probe_start + probe_len].astype(np.float64)
    probe = probe - probe.mean()
    probe_norm = float(np.sqrt(np.sum(probe * probe)) + 1e-12)
    best_lag = 0
    best_score = -2.0
    for lag in range(-search, search + 1):
        out_start = expected_start + probe_start + lag
        if out_start < 0 or out_start + probe_len > len(output_mono):
            continue
        candidate = output_mono[out_start : out_start + probe_len].astype(np.float64)
        candidate = candidate - candidate.mean()
        score = float(np.dot(candidate, probe) / (float(np.sqrt(np.sum(candidate * candidate)) + 1e-12) * probe_norm))
        if score > best_score:
            best_score = score
            best_lag = lag
    return best_lag, best_score
