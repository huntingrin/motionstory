"""FFmpeg-backed decoding plus deterministic PCM16 WAV writing."""
from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from .errors import AudioError

SAMPLE_RATE = 48000
CHANNELS = 2

# Same voice conditioning as the reference mix: remove rumble, gentle compression.
VOICE_FILTER = "highpass=f=70,acompressor=threshold=0.275:ratio=1.8:attack=12:release=120"

# Decode failures are almost always a bad path or a non-audio file; keep the useful tail.
_ERROR_TAIL = 900


def ffmpeg_path() -> str:
    found = shutil.which("ffmpeg")
    if not found:
        raise AudioError("未找到 ffmpeg：请先在本机安装 ffmpeg 并在 PATH 中可用。")
    return found


def decode_audio(path: Path, label: str, *, audio_filter: str | None = None) -> np.ndarray:
    """Decode the first audio stream to 48 kHz stereo float32 without altering length semantics."""
    command = [ffmpeg_path(), "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0", "-vn"]
    if audio_filter:
        command += ["-af", audio_filter]
    command += ["-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS), "-f", "f32le", "-"]
    try:
        completed = subprocess.run(command, capture_output=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as exc:
        raise AudioError(f"{label} 解码超时：{path}") from exc
    except OSError as exc:
        raise AudioError(f"{label} 无法调用 ffmpeg 解码 {path}：{exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()[-_ERROR_TAIL:]
        raise AudioError(f"{label} 解码失败：{path}（{detail or 'ffmpeg 退出码非零，无详细输出'}）")
    payload = completed.stdout
    if not payload:
        raise AudioError(f"{label} 解码结果为空（没有可用音频流）：{path}")
    if len(payload) % (4 * CHANNELS) != 0:
        raise AudioError(f"{label} 解码结果不是完整的立体声浮点帧：{path}")
    samples = np.frombuffer(payload, dtype="<f4").reshape(-1, CHANNELS).astype(np.float32, copy=True)
    if not np.isfinite(samples).all():
        raise AudioError(f"{label} 含非有限采样值，无法混音：{path}")
    return samples


def write_pcm16(path: Path, samples: np.ndarray) -> None:
    """Write stereo float32 samples as 48 kHz 16-bit PCM WAV."""
    if samples.ndim != 2 or samples.shape[1] != CHANNELS:
        raise AudioError(f"内部错误：WAV 数据形状应为 (n, 2)，实际 {samples.shape}")
    pcm = np.round(np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(CHANNELS)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm.tobytes())


def read_wav_header(path: Path) -> dict[str, int]:
    """Read back the written WAV header and frame count for verification."""
    try:
        with wave.open(str(path), "rb") as handle:
            return {
                "channels": handle.getnchannels(),
                "sample_width": handle.getsampwidth(),
                "sample_rate": handle.getframerate(),
                "frames": handle.getnframes(),
            }
    except (OSError, wave.Error) as exc:
        raise AudioError(f"无法重新读取生成的 WAV：{path}（{exc}）") from exc
