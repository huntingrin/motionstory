"""Read and validate the audio-facing view of timeline.json.

Only fields that affect sound are owned here. The CLI owns the full timeline
schema; this boundary refuses anything that would make cue placement or asset
resolution ambiguous instead of silently repairing it.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import AudioError

TIMELINE_EPS = 1e-3


@dataclass(frozen=True)
class Resource:
    rel_path: str
    path: Path


@dataclass(frozen=True)
class VoiceCue:
    shot_id: str
    resource: Resource
    start_s: float
    shot_end_s: float


@dataclass(frozen=True)
class SfxCue:
    shot_id: str
    resource: Resource
    start_s: float
    shot_end_s: float


@dataclass(frozen=True)
class TimelineSpec:
    title: str
    duration_s: float
    shots_count: int
    music: Resource | None
    voice_cues: tuple[VoiceCue, ...]
    sfx_cues: tuple[SfxCue, ...]


def _reject_constant(token: str) -> Any:
    raise ValueError(f"不允许非有限数值 {token}")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _check_relative_file(project_root: Path, value: Any, label: str, issues: list[str]) -> Resource | None:
    if not isinstance(value, str) or not value.strip():
        issues.append(f"{label}: 必须是非空的相对路径字符串")
        return None
    if os.path.isabs(value) or value.startswith("~"):
        issues.append(f"{label}: 必须是相对工程根目录的路径，不能使用绝对路径：{value!r}")
        return None
    candidate = project_root / value
    try:
        root_resolved = project_root.resolve()
        resolved = candidate.resolve(strict=False)
    except (OSError, ValueError) as exc:
        issues.append(f"{label}: 路径无效：{value!r}（{exc}）")
        return None
    if resolved != root_resolved and root_resolved not in resolved.parents:
        issues.append(f"{label}: 路径超出工程根目录：{value!r}")
        return None
    try:
        exists = candidate.exists()
        is_file = candidate.is_file() if exists else False
    except (OSError, ValueError) as exc:
        issues.append(f"{label}: 路径无法访问：{value!r}（{exc}）")
        return None
    if not exists:
        issues.append(f"{label}: 文件不存在：{value!r}（相对工程根目录 {project_root}；请补齐素材或修正相对路径）")
        return None
    if not is_file:
        issues.append(f"{label}: 不是普通文件：{value!r}")
        return None
    return Resource(rel_path=value, path=candidate)


def _load_json(path: Path) -> Any:
    if not path.exists():
        raise AudioError(f"未找到 timeline.json：{path}（请先运行 plan 生成时间线）")
    if not path.is_file():
        raise AudioError(f"timeline.json 不是文件：{path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AudioError(f"timeline.json 读取失败或不是 UTF-8：{path}（{exc}）") from exc
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise AudioError(
            f"timeline.json 不是有效的 JSON：第 {exc.lineno} 行第 {exc.colno} 列，{exc.msg}"
        ) from exc
    except ValueError as exc:
        raise AudioError(f"timeline.json 含无效数值：{exc}") from exc


def load_timeline(project_root: Path) -> TimelineSpec:
    """Parse and validate the timeline; raise AudioError listing every fixable issue."""
    if not project_root.is_dir():
        raise AudioError(f"工程目录不存在：{project_root}")
    data = _load_json(project_root / "timeline.json")
    if not isinstance(data, dict):
        raise AudioError("timeline.json 顶层必须是 JSON 对象。")

    issues: list[str] = []
    title = data.get("title")
    if not isinstance(title, str) or not title.strip():
        title = ""
        issues.append("timeline.title: 缺少非空标题字符串")

    duration: float | None = None
    raw_duration = data.get("duration_s")
    if "duration_s" not in data:
        issues.append("timeline.duration_s: 缺少字段，必须为正数秒")
    elif not _is_number(raw_duration):
        issues.append("timeline.duration_s: 必须是数值秒，不能是字符串、null 或布尔值")
    elif float(raw_duration) <= 0:
        issues.append("timeline.duration_s: 必须大于 0 秒")
    else:
        duration = float(raw_duration)

    music: Resource | None = None
    if "music" in data:
        music = _check_relative_file(project_root, data["music"], "timeline.music", issues)

    shots = data.get("shots")
    voice_cues: list[VoiceCue] = []
    sfx_cues: list[SfxCue] = []
    shots_count = 0
    if "shots" not in data:
        issues.append("timeline.shots: 缺少字段，必须是非空数组")
        shots = None
    elif not isinstance(shots, list):
        issues.append("timeline.shots: 必须是数组")
        shots = None
    elif not shots:
        issues.append("timeline.shots: 不能为空")
        shots = None

    if shots is not None:
        shots_count = len(shots)
        seen_ids: set[str] = set()
        previous_end: float | None = None
        for index, shot in enumerate(shots):
            label = f"timeline.shots[{index}]"
            if not isinstance(shot, dict):
                issues.append(f"{label}: 必须是对象")
                previous_end = None
                continue
            shot_id = shot.get("id")
            if not isinstance(shot_id, str) or not shot_id.strip():
                issues.append(f"{label}.id: 必须是非空字符串")
                shot_id = f"#{index}"
            elif shot_id in seen_ids:
                issues.append(f"{label}.id: 镜头编号重复：{shot_id!r}")
            else:
                seen_ids.add(shot_id)
            label = f"timeline.shots[{index}](id={shot_id})"
            start = shot.get("start_s")
            end = shot.get("end_s")
            start_ok = _is_number(start)
            end_ok = _is_number(end)
            timing_ok = False
            if not start_ok:
                issues.append(f"{label}.start_s: 必须是数值秒")
            if not end_ok:
                issues.append(f"{label}.end_s: 必须是数值秒")
            if start_ok and end_ok:
                start_f, end_f = float(start), float(end)
                timing_ok = True
                if start_f < 0:
                    issues.append(f"{label}.start_s: 不能小于 0")
                    timing_ok = False
                if end_f <= start_f:
                    issues.append(f"{label}.end_s: 必须大于 start_s（当前 {start_f} -> {end_f}）")
                    timing_ok = False
                if index == 0 and abs(start_f) > TIMELINE_EPS:
                    issues.append(f"{label}.start_s: 第一镜必须从 0 秒开始（当前 {start_f}）")
                    timing_ok = False
                if previous_end is not None and abs(start_f - previous_end) > TIMELINE_EPS:
                    issues.append(
                        f"{label}.start_s: 必须与上一镜 end_s 连续（上一镜 {previous_end}，当前 {start_f}；不能留空或重叠）"
                    )
                    timing_ok = False
                if duration is not None and end_f > duration + TIMELINE_EPS:
                    issues.append(f"{label}.end_s: 超出 timeline.duration_s={duration}（当前 {end_f}）")
                    timing_ok = False
                if index == len(shots) - 1 and duration is not None and abs(end_f - duration) > TIMELINE_EPS:
                    issues.append(
                        f"{label}.end_s: 最后一镜必须结束于 duration_s={duration}（当前 {end_f}；变长请重排镜头，不能硬裁或补空白）"
                    )
                    timing_ok = False
                previous_end = end_f
            else:
                previous_end = None

            if "voice" in shot:
                resource = _check_relative_file(project_root, shot["voice"], f"{label}.voice", issues)
                if resource is not None and timing_ok:
                    voice_cues.append(
                        VoiceCue(shot_id=shot_id, resource=resource, start_s=float(start), shot_end_s=float(end))
                    )
            if "sfx" in shot:
                resource = _check_relative_file(project_root, shot["sfx"], f"{label}.sfx", issues)
                if resource is not None and timing_ok:
                    sfx_cues.append(
                        SfxCue(shot_id=shot_id, resource=resource, start_s=float(start), shot_end_s=float(end))
                    )

    if issues:
        raise AudioError("timeline.json 无法混音，请修正以下缺项：\n - " + "\n - ".join(issues))
    assert duration is not None
    return TimelineSpec(
        title=title,
        duration_s=duration,
        shots_count=shots_count,
        music=music,
        voice_cues=tuple(voice_cues),
        sfx_cues=tuple(sfx_cues),
    )
