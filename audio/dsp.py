"""Pure signal-processing decisions for the mix.

The policy numbers below were chosen from a short-clip bake-off on self-made
material: voice is levelled per clip, music breathes in the gaps and ducks
smoothly under speech, the mid band yields slightly while speech is present,
and a shared peak limiter protects the master.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, sosfilt

from .media import SAMPLE_RATE
from .metrics import clip_loudness

# Mixing policy (deliberately named in one place).
TARGET_LUFS = -16.0
TRUE_PEAK_CEILING_DBTP = -1.0
LIMIT_CEILING_DBFS = -2.0
VOICE_TARGET_LUFS = -17.0
VOICE_ADJUST_LIMIT_DB = 6.0
VOICE_FADE_IN_S = 0.028
VOICE_FADE_OUT_S = 0.032
MUSIC_BED_LUFS = -20.0
MUSIC_FADE_IN_S = 0.02
MUSIC_FADE_OUT_S = 1.5
MUSIC_LOOP_MAX_CROSSFADE_S = 0.5
DUCK_DEPTH_DB = -8.0
DUCK_ATTACK_S = 0.22
DUCK_RELEASE_S = 0.35
CARVE_BAND_HZ = (500.0, 3900.0)
CARVE_DEPTH = 0.21
SFX_PEAK_DBFS = -9.0
SFX_DUCK_DEPTH_DB = -3.0
LIMITER_LOOKAHEAD_SAMPLES = 2401  # 50 ms sliding peak window
LIMITER_SMOOTH_SAMPLES = 1153     # 24 ms gain smoothing
TP_GUARD_STEP_DB = 0.2


def gain_from_db(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def apply_fades(samples: np.ndarray, fade_in_s: float, fade_out_s: float) -> np.ndarray:
    """Copy samples with smooth fades, shrinking fades for very short clips."""
    y = samples.copy()
    n = len(y)
    fade_in = min(int(round(fade_in_s * SAMPLE_RATE)), n // 4)
    fade_out = min(int(round(fade_out_s * SAMPLE_RATE)), n // 4)
    if fade_in > 0:
        curve = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fade_in, dtype=np.float32))
        y[:fade_in] *= curve[:, None]
    if fade_out > 0:
        curve = 0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, fade_out, dtype=np.float32))
        y[-fade_out:] *= curve[:, None]
    return y


def normalize_voice_clip(clip: np.ndarray) -> tuple[np.ndarray, float, float | None]:
    """Fade, then set each voice clip near VOICE_TARGET_LUFS within a bounded trim."""
    faded = apply_fades(clip, VOICE_FADE_IN_S, VOICE_FADE_OUT_S)
    lufs = clip_loudness(faded)
    if lufs is None:
        return faded, 0.0, None
    adjust_db = float(np.clip(VOICE_TARGET_LUFS - lufs, -VOICE_ADJUST_LIMIT_DB, VOICE_ADJUST_LIMIT_DB))
    return faded * np.float32(gain_from_db(adjust_db)), adjust_db, lufs


def build_music_bed(music: np.ndarray, target_samples: int) -> tuple[np.ndarray, dict]:
    """Fit music to the timeline: loop with equal-power crossfades if shorter, otherwise use its head."""
    length = len(music)
    if length == 0:
        raise ValueError("music clip is empty")
    if length >= target_samples:
        bed = music[:target_samples].copy()
        info = {
            "looped": False,
            "loop_count": 1,
            "crossfade_s": 0.0,
            "loop_period_s": None,
            "source_trimmed": length > target_samples,
            "source_covers_timeline": True,
        }
        return bed, info
    crossfade = min(
        int(round(MUSIC_LOOP_MAX_CROSSFADE_S * SAMPLE_RATE)),
        max(0, int(length * 0.2)),
    )
    period = max(1, length - crossfade)
    if crossfade > 0:
        x = np.linspace(0.0, np.pi / 2.0, crossfade, dtype=np.float32)
        fade_out = np.cos(x)
        fade_in = np.sin(x)
    else:
        fade_out = fade_in = None
    out = np.zeros((target_samples, 2), dtype=np.float32)
    start = 0
    copies = 0
    while start < target_samples:
        available = min(length, target_samples - start)
        segment = music[:available]
        if copies == 0:
            out[start : start + available] = segment
        elif crossfade > 0:
            overlap = min(crossfade, available)
            out[start : start + overlap] *= fade_out[:overlap, None]
            out[start : start + overlap] += segment[:overlap] * fade_in[:overlap, None]
            if available > overlap:
                out[start + overlap : start + available] = segment[overlap:]
        else:
            out[start : start + available] = segment
        copies += 1
        start += period
    info = {
        "looped": True,
        "loop_count": copies,
        "crossfade_s": round(crossfade / SAMPLE_RATE, 6),
        "loop_period_s": round(period / SAMPLE_RATE, 6),
        "source_trimmed": False,
        "source_covers_timeline": False,
    }
    return out, info


def normalize_music(music: np.ndarray) -> tuple[np.ndarray, float, float | None]:
    lufs = clip_loudness(music)
    if lufs is None:
        raise ValueError("music is silent")
    adjust_db = MUSIC_BED_LUFS - lufs
    return music * np.float32(gain_from_db(adjust_db)), adjust_db, lufs


def build_duck_envelope(target_samples: int, speech_intervals: list[tuple[float, float]]) -> np.ndarray:
    """Smooth amount in [0, 1] that reaches 1 at every speech onset and releases after speech."""
    duck = np.zeros(target_samples, dtype=np.float32)
    for start_s, end_s in speech_intervals:
        begin = max(0, int(round((start_s - DUCK_ATTACK_S) * SAMPLE_RATE)))
        finish = min(target_samples, int(round((end_s + DUCK_RELEASE_S) * SAMPLE_RATE)))
        if finish <= begin:
            continue
        t = np.arange(begin, finish, dtype=np.float64) / SAMPLE_RATE
        up = np.clip((t - (start_s - DUCK_ATTACK_S)) / DUCK_ATTACK_S, 0.0, 1.0)
        down = np.clip(((end_s + DUCK_RELEASE_S) - t) / DUCK_RELEASE_S, 0.0, 1.0)
        curve = np.minimum(1.0, np.minimum(up, down))
        amount = (0.5 - 0.5 * np.cos(np.pi * curve)).astype(np.float32)
        duck[begin:finish] = np.maximum(duck[begin:finish], amount)
    return duck


def shape_music(bed: np.ndarray, duck: np.ndarray) -> np.ndarray:
    """Duck the bed under speech and let its mid band yield slightly while voice is present."""
    out = bed.copy()
    if CARVE_DEPTH > 0 and np.any(duck > 0):
        sos = butter(2, list(CARVE_BAND_HZ), btype="bandpass", fs=SAMPLE_RATE, output="sos")
        mid = sosfilt(sos, bed, axis=0).astype(np.float32)
        out -= mid * (duck[:, None] * np.float32(CARVE_DEPTH))
    out *= (10.0 ** (DUCK_DEPTH_DB * duck / 20.0)).astype(np.float32)[:, None]
    return out


def shape_sfx(sfx_bus: np.ndarray, duck: np.ndarray) -> np.ndarray:
    if not np.any(duck > 0):
        return sfx_bus
    return sfx_bus * (10.0 ** (SFX_DUCK_DEPTH_DB * duck / 20.0)).astype(np.float32)[:, None]


def normalize_sfx_clip(clip: np.ndarray) -> tuple[np.ndarray, float]:
    peak = float(np.max(np.abs(clip)))
    if peak <= 1e-9:
        raise ValueError("sfx is silent")
    gain_db = SFX_PEAK_DBFS - 20.0 * float(np.log10(peak))
    return clip * np.float32(gain_from_db(gain_db)), gain_db


def master_mix(
    mix: np.ndarray,
    *,
    target_lufs: float = TARGET_LUFS,
    ceiling_db: float = LIMIT_CEILING_DBFS,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Scale to the integrated target, then apply a shared smooth look-ahead peak limiter.

    Returns (mastered, combined_gain_per_sample, info). combined_gain includes the
    scalar mastering gain and the limiter curve so stems stay comparable.
    """
    n = len(mix)
    if not np.any(mix):
        return mix.copy(), np.ones(n, dtype=np.float32), {
            "pre_master_lufs": None,
            "master_gain_db": 0.0,
            "max_limiter_reduction_db": 0.0,
            "ceiling_dbfs": ceiling_db,
            "limited": False,
        }
    lufs = clip_loudness(mix)
    if lufs is None:
        return np.zeros_like(mix), np.ones(n, dtype=np.float32), {
            "pre_master_lufs": None,
            "master_gain_db": 0.0,
            "max_limiter_reduction_db": 0.0,
            "ceiling_dbfs": ceiling_db,
            "limited": False,
        }
    gain_db = target_lufs - lufs
    scalar = np.float32(gain_from_db(gain_db))
    y = mix * scalar
    ceiling = gain_from_db(ceiling_db)
    peak = np.max(np.abs(y), axis=1)
    if float(peak.max()) <= ceiling:
        limiter_gain = np.ones(n, dtype=np.float32)
        reduction_db = 0.0
        limited = False
    else:
        envelope = maximum_filter1d(peak, size=LIMITER_LOOKAHEAD_SAMPLES, mode="nearest")
        atten = np.minimum(1.0, ceiling / np.maximum(envelope, 1e-9)).astype(np.float32)
        smooth = uniform_filter1d(atten, size=LIMITER_SMOOTH_SAMPLES, mode="nearest")
        limiter_gain = np.minimum(smooth, atten).astype(np.float32)
        y = y * limiter_gain[:, None]
        reduction_db = float(-20.0 * np.log10(max(1e-9, float(np.min(limiter_gain)))))
        limited = True
    y = y.astype(np.float32)
    info = {
        "pre_master_lufs": round(float(lufs), 3),
        "master_gain_db": round(float(gain_db), 3),
        "max_limiter_reduction_db": round(reduction_db, 3),
        "ceiling_dbfs": ceiling_db,
        "limited": limited,
    }
    return y, (limiter_gain * scalar).astype(np.float32), info
