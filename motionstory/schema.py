"""Validation and canonical data helpers for brief.json and timeline.json.

All issues are returned as actionable strings. Callers decide whether an
issue blocks a command.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any

from .errors import MotionstoryError

# Small tolerance for decimal second values produced by different modules.
TIMELINE_EPS = 1e-3

BRIEF_TEXT_FIELDS = ("title", "goal", "style", "requirements", "direction")
BRIEF_KEYS = set(BRIEF_TEXT_FIELDS) | {"duration_s", "sources", "beats", "music"}
SOURCE_KEYS = {"id", "path"}
BEAT_REQUIRED = ("purpose", "title", "text", "source_ids", "show_source", "layout", "weight")
BEAT_KEYS = set(BEAT_REQUIRED) | {"image", "voice", "sfx"}
SHOT_REQUIRED = (
    "id",
    "start_s",
    "end_s",
    "purpose",
    "title",
    "text",
    "source_ids",
    "show_source",
    "layout",
)
SHOT_KEYS = set(SHOT_REQUIRED) | {"image", "voice", "sfx"}
TIMELINE_KEYS = {"title", "duration_s", "style", "direction", "sources", "music", "shots"}
CONFIRMABLE_KEYS = ("title", "goal", "duration_s", "style", "requirements", "direction", "sources")


def _reject_constant(token: str) -> Any:
    raise ValueError(f"不允许非有限数值 {token}")


def load_json(path: Path, label: str) -> Any:
    if not path.exists():
        raise MotionstoryError(f"{label} 不存在：{path}")
    if not path.is_file():
        raise MotionstoryError(f"{label} 不是文件：{path}")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise MotionstoryError(f"{label} 不是有效的 UTF-8 文本：{path}（{exc}）") from exc
    except OSError as exc:
        raise MotionstoryError(f"{label} 读取失败：{path}（{exc}）") from exc
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise MotionstoryError(
            f"{label} 不是有效的 JSON：第 {exc.lineno} 行第 {exc.colno} 列，{exc.msg}"
        ) from exc
    except ValueError as exc:
        raise MotionstoryError(f"{label} 含无效数值：{exc}") from exc


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_relative_file(project_root: Path, value: Any, label: str, issues: list[str]) -> None:
    if not isinstance(value, str) or not value.strip():
        issues.append(f"{label}: 必须是非空的相对路径字符串")
        return
    if os.path.isabs(value) or value.startswith("~"):
        issues.append(f"{label}: 必须是相对工程根目录的路径，不能使用绝对路径：{value!r}")
        return
    candidate = project_root / value
    try:
        root_resolved = project_root.resolve()
        resolved = candidate.resolve(strict=False)
    except (OSError, ValueError) as exc:
        issues.append(f"{label}: 路径无效：{value!r}（{exc}）")
        return
    if resolved != root_resolved and root_resolved not in resolved.parents:
        issues.append(f"{label}: 路径超出工程根目录：{value!r}")
        return
    try:
        exists = candidate.exists()
        is_file = candidate.is_file() if exists else False
    except (OSError, ValueError) as exc:
        issues.append(f"{label}: 路径无法访问：{value!r}（{exc}）")
        return
    if not exists:
        issues.append(f"{label}: 文件不存在：{value!r}（相对工程根目录 {project_root}；请把素材放进工程并修正相对路径）")
        return
    if not is_file:
        issues.append(f"{label}: 不是普通文件：{value!r}")


def _validate_sources(project_root: Path, value: Any, label: str, issues: list[str]) -> set[str]:
    ids: set[str] = set()
    if not isinstance(value, list):
        issues.append(f"{label}: 必须是数组，每项为 {{\"id\": 字符串, \"path\": 相对路径}}")
        return ids
    for index, item in enumerate(value):
        item_label = f"{label}[{index}]"
        if not isinstance(item, dict):
            issues.append(f"{item_label}: 必须是包含 id 和 path 的对象")
            continue
        unknown = sorted(set(item) - SOURCE_KEYS)
        if unknown:
            issues.append(f"{item_label}: 未知字段 {', '.join(unknown)}（只允许 id 和 path）")
        source_id = item.get("id")
        if not _is_text(source_id):
            issues.append(f"{item_label}.id: 必须是非空字符串")
        elif source_id in ids:
            issues.append(f"{item_label}.id: 来源编号重复：{source_id!r}")
        else:
            ids.add(source_id)
        if "path" not in item:
            issues.append(f"{item_label}.path: 缺少相对工程根目录的素材路径")
        else:
            _check_relative_file(project_root, item.get("path"), f"{item_label}.path", issues)
    return ids


def _validate_source_ids(value: Any, label: str, source_ids: set[str], issues: list[str]) -> None:
    if not isinstance(value, list):
        issues.append(f"{label}: 必须是字符串数组，引用 sources 里的 id")
        return
    for index, item in enumerate(value):
        if not _is_text(item):
            issues.append(f"{label}[{index}]: 必须是非空字符串")
        elif item not in source_ids:
            issues.append(f"{label}[{index}]: 来源编号 {item!r} 不在 sources 中")


def _validate_beat(
    project_root: Path, index: int, beat: Any, source_ids: set[str], issues: list[str]
) -> None:
    label = f"brief.beats[{index}]"
    if not isinstance(beat, dict):
        issues.append(f"{label}: 必须是对象")
        return
    unknown = sorted(set(beat) - BEAT_KEYS)
    if unknown:
        issues.append(f"{label}: 未知字段 {', '.join(unknown)}")
    for key in ("purpose", "title", "text", "layout"):
        value = beat.get(key)
        if key not in beat:
            issues.append(f"{label}.{key}: 缺少字段，必须是非空字符串")
        elif not isinstance(value, str):
            issues.append(f"{label}.{key}: 必须是字符串")
        elif not value.strip():
            issues.append(f"{label}.{key}: 不能为空")
    if "source_ids" not in beat:
        issues.append(f"{label}.source_ids: 缺少字段，必须是引用 sources 的字符串数组")
    else:
        _validate_source_ids(beat.get("source_ids"), f"{label}.source_ids", source_ids, issues)
    if "show_source" not in beat:
        issues.append(f"{label}.show_source: 缺少字段，必须是布尔值 true 或 false")
    elif not isinstance(beat.get("show_source"), bool):
        issues.append(f"{label}.show_source: 必须是布尔值 true 或 false")
    if "weight" not in beat:
        issues.append(f"{label}.weight: 缺少字段，必须是大于 0 的数值")
    elif not _is_number(beat.get("weight")):
        issues.append(f"{label}.weight: 必须是数值，不能是字符串或布尔值")
    elif beat["weight"] <= 0:
        issues.append(f"{label}.weight: 必须大于 0")
    for key in ("image", "voice", "sfx"):
        if key in beat:
            _check_relative_file(project_root, beat[key], f"{label}.{key}", issues)


def validate_brief(project_root: Path, data: Any, *, require_beats: bool = False) -> list[str]:
    if not isinstance(data, dict):
        return ["brief.json: 顶层必须是 JSON 对象"]
    issues: list[str] = []
    unknown = sorted(set(data) - BRIEF_KEYS)
    if unknown:
        issues.append(
            "brief.json: 未知字段 " + ", ".join(unknown)
            + "（约定字段：title, goal, duration_s, style, requirements, direction, sources, beats，可选 music）"
        )
    for key in ("title", "goal"):
        _validate_text_field(data, key, issues)
    if "duration_s" not in data:
        issues.append("brief.duration_s: 缺少字段，必须为正数秒")
    elif not _is_number(data["duration_s"]):
        issues.append("brief.duration_s: 必须是数值秒，不能是字符串、null 或布尔值")
    elif data["duration_s"] <= 0:
        issues.append("brief.duration_s: 必须大于 0 秒")
    for key in ("style", "requirements", "direction"):
        _validate_text_field(data, key, issues)

    source_ids: set[str] = set()
    if "sources" not in data:
        issues.append("brief.sources: 缺少字段，必须至少提供一份本地原料")
    else:
        raw_sources = data["sources"]
        source_ids = _validate_sources(project_root, raw_sources, "brief.sources", issues)
        if isinstance(raw_sources, list) and not raw_sources:
            issues.append("brief.sources: 没有原料；请至少提供一份本地原料，并把素材放进工程后用相对路径登记")

    if "music" in data:
        _check_relative_file(project_root, data["music"], "brief.music", issues)

    if "beats" not in data:
        issues.append("brief.beats: 缺少字段（确认前可为空数组 []）")
    elif not isinstance(data["beats"], list):
        issues.append("brief.beats: 必须是数组")
    else:
        if require_beats and not data["beats"]:
            issues.append("brief.beats: 时间线生成前必须按方案填写叙事段落，当前为空")
        for index, beat in enumerate(data["beats"]):
            _validate_beat(project_root, index, beat, source_ids, issues)
    return issues


def _validate_text_field(data: dict[str, Any], key: str, issues: list[str]) -> None:
    if key not in data:
        issues.append(f"brief.{key}: 缺少字段，必须是非空字符串")
    elif not isinstance(data[key], str):
        issues.append(f"brief.{key}: 必须是字符串")
    elif not data[key].strip():
        issues.append(f"brief.{key}: 不能为空（需要填写实际内容；可选要求请写明“无”）")


def validate_timeline(project_root: Path, data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["timeline.json: 顶层必须是 JSON 对象"]
    issues: list[str] = []
    for key in ("title", "style", "direction"):
        if key not in data:
            issues.append(f"timeline.{key}: 缺少字段，必须是非空字符串")
        elif not _is_text(data[key]):
            issues.append(f"timeline.{key}: 必须是非空字符串")
    if "duration_s" not in data:
        issues.append("timeline.duration_s: 缺少字段，必须为正数秒")
        duration = None
    elif not _is_number(data["duration_s"]):
        issues.append("timeline.duration_s: 必须是数值秒")
        duration = None
    elif data["duration_s"] <= 0:
        issues.append("timeline.duration_s: 必须大于 0 秒")
        duration = None
    else:
        duration = float(data["duration_s"])

    if "sources" not in data:
        issues.append("timeline.sources: 缺少字段，结构与 brief.sources 相同")
        source_ids: set[str] = set()
    else:
        source_ids = _validate_sources(project_root, data["sources"], "timeline.sources", issues)
        if isinstance(data["sources"], list) and not data["sources"]:
            issues.append("timeline.sources: 不能为空，来源指向原料")

    if "music" in data:
        _check_relative_file(project_root, data["music"], "timeline.music", issues)

    shots = data.get("shots")
    if "shots" not in data:
        issues.append("timeline.shots: 缺少字段，必须是非空数组")
        return issues
    if not isinstance(shots, list):
        issues.append("timeline.shots: 必须是数组")
        return issues
    if not shots:
        issues.append("timeline.shots: 不能为空")
        return issues

    seen_ids: set[str] = set()
    previous_end: float | None = None
    for index, shot in enumerate(shots):
        label = f"timeline.shots[{index}]"
        if not isinstance(shot, dict):
            issues.append(f"{label}: 必须是对象")
            previous_end = None
            continue
        unknown = sorted(set(shot) - SHOT_KEYS)
        if unknown:
            issues.append(f"{label}: 未知字段 {', '.join(unknown)}")
        shot_id = shot.get("id")
        if not _is_text(shot_id):
            issues.append(f"{label}.id: 必须是非空字符串")
        elif shot_id in seen_ids:
            issues.append(f"{label}.id: 镜头编号重复：{shot_id!r}")
        else:
            seen_ids.add(shot_id)
        start = shot.get("start_s")
        end = shot.get("end_s")
        start_ok = _is_number(start)
        end_ok = _is_number(end)
        if not start_ok:
            issues.append(f"{label}.start_s: 必须是数值秒")
        if not end_ok:
            issues.append(f"{label}.end_s: 必须是数值秒")
        if start_ok and end_ok:
            start_f, end_f = float(start), float(end)
            if start_f < 0:
                issues.append(f"{label}.start_s: 不能小于 0")
            if end_f <= start_f:
                issues.append(f"{label}.end_s: 必须大于 start_s（当前 {start_f} -> {end_f}）")
            if index == 0 and abs(start_f) > TIMELINE_EPS:
                issues.append(f"{label}.start_s: 第一镜必须从 0 秒开始（当前 {start_f}）")
            if previous_end is not None and abs(start_f - previous_end) > TIMELINE_EPS:
                issues.append(
                    f"{label}.start_s: 必须与上一镜 end_s 连续（上一镜 {previous_end}，当前 {start_f}；不能留空或重叠）"
                )
            if duration is not None and end_f > duration + TIMELINE_EPS:
                issues.append(f"{label}.end_s: 超出 timeline.duration_s={duration}（当前 {end_f}）")
            if index == len(shots) - 1 and duration is not None and abs(end_f - duration) > TIMELINE_EPS:
                issues.append(
                    f"{label}.end_s: 最后一镜必须结束于 duration_s={duration}（当前 {end_f}；变长请重排镜头，不能硬裁或补空白）"
                )
            previous_end = end_f
        else:
            previous_end = None
        for key in ("purpose", "title", "text", "layout"):
            value = shot.get(key)
            if key not in shot:
                issues.append(f"{label}.{key}: 缺少字段")
            elif not isinstance(value, str):
                issues.append(f"{label}.{key}: 必须是字符串")
            elif not value.strip():
                issues.append(f"{label}.{key}: 不能为空")
        if "source_ids" not in shot:
            issues.append(f"{label}.source_ids: 缺少字段，必须是引用 sources 的字符串数组")
        else:
            _validate_source_ids(shot.get("source_ids"), f"{label}.source_ids", source_ids, issues)
        if "show_source" not in shot:
            issues.append(f"{label}.show_source: 缺少字段，必须是布尔值 true 或 false")
        elif not isinstance(shot.get("show_source"), bool):
            issues.append(f"{label}.show_source: 必须是布尔值 true 或 false")
        for key in ("image", "voice", "sfx"):
            if key in shot:
                _check_relative_file(project_root, shot[key], f"{label}.{key}", issues)
    return issues


def validate_timeline_against_brief(timeline: Any, brief: Any) -> list[str]:
    """Check that timeline fixes the confirmed brief and never reuses another length."""
    if not isinstance(timeline, dict) or not isinstance(brief, dict):
        return []
    issues: list[str] = []
    for key in ("title", "style", "direction"):
        if timeline.get(key) != brief.get(key):
            issues.append(f"timeline.{key} 与 brief.{key} 不一致")
    t_duration, b_duration = timeline.get("duration_s"), brief.get("duration_s")
    if _is_number(t_duration) and _is_number(b_duration):
        if abs(float(t_duration) - float(b_duration)) > TIMELINE_EPS:
            issues.append(
                f"timeline.duration_s={t_duration} 与已确认的 brief.duration_s={b_duration} 不一致；旧片长不能沿用，请按新时长重新 plan"
            )
    elif _is_number(b_duration):
        issues.append("timeline.duration_s 无效，无法与已确认的 brief.duration_s 核对")

    def _source_map(value: Any) -> dict[str, Any]:
        if not isinstance(value, list):
            return {}
        return {
            item["id"]: item.get("path")
            for item in value
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }

    if _source_map(timeline.get("sources")) != _source_map(brief.get("sources")):
        issues.append("timeline.sources 与 brief.sources 不一致（来源编号或路径不同）")
    if timeline.get("music") != brief.get("music"):
        issues.append("timeline.music 与 brief.music 不一致")
    return issues


def confirmable_snapshot(brief: dict[str, Any]) -> dict[str, Any]:
    """Return the fields a user confirms. Beats are deliberately excluded."""
    snapshot: dict[str, Any] = {}
    for key in CONFIRMABLE_KEYS:
        if key not in brief:
            continue
        value = copy.deepcopy(brief[key])
        if key == "duration_s" and _is_number(value):
            value = float(value)
        snapshot[key] = value
    if "music" in brief:
        snapshot["music"] = copy.deepcopy(brief["music"])
    return snapshot


def changed_fields(snapshot: Any, current_snapshot: Any) -> list[str]:
    if not isinstance(snapshot, dict) or not isinstance(current_snapshot, dict):
        return []
    keys = sorted(set(snapshot) | set(current_snapshot))
    changed = []
    for key in keys:
        if key not in snapshot or key not in current_snapshot:
            changed.append(key)
        elif canonical_json(snapshot[key]) != canonical_json(current_snapshot[key]):
            changed.append(key)
    return changed
