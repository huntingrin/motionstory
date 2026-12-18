"""Reading-and-listening floors plus purpose-shaped breathing room.

Chosen from a two-strategy prototyping comparison: proportionally scaling one
estimate silently starves light shots when weights are skewed and mechanically
stretches every shot when the running time grows. Here every shot keeps a floor derived from
its own reading load, narration, sound cue and layout purpose; spare time is
then handed out in two purpose-shaped bands led by the authored weight. A
target below the floors or above the comfortable capacity is a planning error
that asks for content to change, never a silent squeeze or blank padding.

Narration is never estimated from text or path characters. The brief boundary
measures the real local audio file behind `beat.voice` and stores its duration
on the Beat; the lead and tail below remain pacing guard bands around that
measured duration. Real audio is never changed or stretched.
"""

from __future__ import annotations

import math
import re
import statistics
from dataclasses import dataclass

from .errors import DirectorError
from .model import Beat

READ_ACQUIRE_S = 0.40
READ_S_PER_UNIT = 0.20
VOICE_LEAD_S = 0.45
VOICE_TAIL_S = 0.60
SFX_SLOT_S = 1.20
SFX_BREATH_S = 0.60


@dataclass(frozen=True)
class PurposeProfile:
    """Comfortable dwell shape for one layout: minimum hold, band 1, band 2."""

    min_hold_s: float
    air_s: float
    long_s: float


# Known layouts; other layout names are accepted extensions and use DEFAULT_PROFILE.
PROFILES: dict[str, PurposeProfile] = {
    "title": PurposeProfile(1.8, 2.4, 10.8),
    "quote": PurposeProfile(2.0, 1.2, 5.4),
    "evidence": PurposeProfile(2.0, 1.4, 6.5),
    "image": PurposeProfile(2.2, 3.0, 16.2),
    "closing": PurposeProfile(2.0, 2.4, 10.8),
}
DEFAULT_PROFILE = PurposeProfile(1.8, 1.8, 7.6)

_TOKEN = re.compile(r"[A-Za-z0-9]+")
_CJK = re.compile(r"[\u3400-\u9fff]")
_COMMAS = "，,、；;"
_STOPS = "。！？!?…"
_BREAKS = "|｜\n/·•"
_SYMBOLS = "%＋+×=≈~-–—"


def reading_units(title: str, text: str) -> float:
    """Estimate how many reading units the on-screen words take."""
    raw = title + ("\n" + text if text else "")
    units = 0.0
    i = 0
    while i < len(raw):
        match = _TOKEN.match(raw, i)
        if match:
            units += max(1.0, 0.4 * len(match.group(0)))
            i = match.end()
            continue
        ch = raw[i]
        i += 1
        if ch.isspace():
            if ch == "\n":
                units += 0.4
            continue
        if ch in _BREAKS:
            units += 0.4
        elif ch in _COMMAS:
            units += 0.35
        elif ch in _STOPS:
            units += 0.70
        elif ch in ":：":
            units += 0.30
        elif ch in _SYMBOLS:
            units += 0.25
        elif _CJK.match(ch) or ch.isalnum():
            units += 1.0
        # Quotation marks and brackets are visual furniture, not read time.
    return units


def read_seconds(title: str, text: str) -> float:
    units = reading_units(title, text)
    return READ_ACQUIRE_S + READ_S_PER_UNIT * units if units > 0 else 0.0


@dataclass(frozen=True)
class Floor:
    total_s: float
    min_hold_s: float
    read_s: float
    voice_s: float
    sfx_slot_s: float
    sfx_breath_s: float


def beat_floor(beat: Beat) -> Floor:
    profile = PROFILES.get(beat.layout, DEFAULT_PROFILE)
    read_s = read_seconds(beat.title, beat.text)
    voice_s = 0.0
    if beat.voice is not None:
        if beat.voice_duration_s is None:
            raise DirectorError("内部错误：旁白缺少实测音频时长")
        voice_s = VOICE_LEAD_S + beat.voice_duration_s + VOICE_TAIL_S
    sfx_slot_s = SFX_SLOT_S if beat.sfx else 0.0
    sfx_breath_s = SFX_BREATH_S if beat.sfx else 0.0
    total_s = max(profile.min_hold_s, read_s, voice_s, sfx_slot_s) + sfx_breath_s
    return Floor(
        total_s=total_s,
        min_hold_s=profile.min_hold_s,
        read_s=read_s,
        voice_s=voice_s,
        sfx_slot_s=sfx_slot_s,
        sfx_breath_s=sfx_breath_s,
    )


def ceil_ms(seconds: float) -> int:
    return math.ceil(seconds * 1000.0 - 1e-9)


def floor_ms(seconds: float) -> int:
    return math.floor(seconds * 1000.0 + 1e-9)


@dataclass(frozen=True)
class Allocation:
    durations_ms: tuple[int, ...]
    floors_ms: tuple[int, ...]
    min_required_s: float
    capacity_s: float


def _describe_floors(beats: tuple[Beat, ...], floors_ms: tuple[int, ...]) -> str:
    return "；".join(
        f"#{i + 1} {beat.layout}「{beat.purpose}」{ms / 1000.0:.3f}s" for i, (beat, ms) in enumerate(zip(beats, floors_ms))
    )


def allocate(beats: tuple[Beat, ...], duration_s: float) -> Allocation:
    """Give every beat its floor, then fill purpose-shaped comfort bands."""
    if not beats:
        raise DirectorError("没有可编排的 beats")
    floor_breakdown = [beat_floor(beat) for beat in beats]
    floors_ms = tuple(ceil_ms(item.total_s) for item in floor_breakdown)
    min_ms = sum(floors_ms)
    total_ms = floor_ms(duration_s)

    if total_ms < min_ms:
        deficit_s = (min_ms - total_ms) / 1000.0
        raise DirectorError(
            [
                f"duration_s={duration_s:g} 秒不足以容纳当前分镜：阅读量与声画提示要求至少 {min_ms / 1000.0:.3f} 秒，差 {deficit_s:.3f} 秒。",
                f"请延长 duration_s，或删减 beats、压缩文案/旁白/音效提示后重新 plan；不要靠硬裁画面或缩短阅读时间凑时长。各段下限: {_describe_floors(beats, floors_ms)}",
            ]
        )

    weights = [beat.weight for beat in beats]
    median_weight = statistics.median(weights)
    relative = [weight / median_weight for weight in weights]
    profiles = [PROFILES.get(beat.layout, DEFAULT_PROFILE) for beat in beats]
    room1 = [profile.air_s * rel * 1000.0 for profile, rel in zip(profiles, relative)]
    room2 = [profile.long_s * rel * 1000.0 for profile, rel in zip(profiles, relative)]
    capacity_ms = min_ms + math.floor(sum(room1) + sum(room2) + 1e-9)
    if total_ms > capacity_ms:
        surplus_s = (total_ms - capacity_ms) / 1000.0
        raise DirectorError(
            [
                f"duration_s={duration_s:g} 秒超过当前分镜的舒适容量 {capacity_ms / 1000.0:.3f} 秒：多出 {surplus_s:.3f} 秒。",
                "继续加时只会把镜头机械拉长或留下空白；请缩短 duration_s，或补充真实内容、拆分为更多 beats、为段落加入需要被读完的文案或声画提示后重新 plan。",
                f"当前各段下限: {_describe_floors(beats, floors_ms)}",
            ]
        )

    slack_ms = total_ms - min_ms
    if slack_ms <= 0:
        extras_float = [0.0] * len(beats)
    else:
        sum_room1 = sum(room1)
        if slack_ms <= sum_room1:
            extras_float = [slack_ms * room / sum_room1 for room in room1]
        else:
            sum_room2 = sum(room2)
            rest = slack_ms - sum_room1
            extras_float = [base + rest * long / sum_room2 for base, long in zip(room1, room2)]

    # Integer milliseconds with largest-remainder rounding: sums hit the target exactly.
    extra_floor = [math.floor(value) for value in extras_float]
    remainder = slack_ms - sum(extra_floor)
    if remainder < 0 or remainder > len(beats):
        raise RuntimeError(f"时间分配取整异常: remainder={remainder}, shots={len(beats)}")
    order = sorted(range(len(beats)), key=lambda i: (-(extras_float[i] - extra_floor[i]), i))
    for i in order[:remainder]:
        extra_floor[i] += 1
    durations_ms = tuple(base + extra for base, extra in zip(floors_ms, extra_floor))
    if sum(durations_ms) != total_ms:
        raise RuntimeError("时间分配未命中目标总长")
    return Allocation(
        durations_ms=durations_ms,
        floors_ms=floors_ms,
        min_required_s=min_ms / 1000.0,
        capacity_s=capacity_ms / 1000.0,
    )
