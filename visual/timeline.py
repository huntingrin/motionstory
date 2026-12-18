"""Read and validate timeline.json at the visual module boundary.

The visual module owns no creative state. It reads the shared timeline file,
keeps the engineering contract's provenance fields intact, and turns them into
an immutable project model for layout and rendering.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import VisualError

WIDTH = 1920
HEIGHT = 1080
FPS = 30
TIMELINE_EPS = 1e-3

TIMELINE_KEYS = {"title", "duration_s", "style", "direction", "sources", "music", "shots"}
SOURCE_KEYS = {"id", "path"}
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


@dataclass(frozen=True)
class Source:
    id: str
    path: str
    resolved_path: Path


@dataclass(frozen=True)
class Shot:
    index: int
    id: str
    start_s: float
    end_s: float
    purpose: str
    title: str
    text: str
    source_ids: tuple[str, ...]
    show_source: bool
    layout: str
    image: str | None = None

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s


@dataclass(frozen=True)
class Project:
    root: Path
    title: str
    duration_s: float
    style: str
    direction: str
    sources: tuple[Source, ...]
    shots: tuple[Shot, ...]

    @property
    def source_map(self) -> dict[str, Source]:
        return {item.id: item for item in self.sources}

    def source_labels(self, shot: Shot) -> tuple[str, ...]:
        """Always-resolvable provenance labels, independent of show_source."""
        return tuple(source_id for source_id in shot.source_ids)


@dataclass(frozen=True)
class FrameSpan:
    shot_index: int
    start_frame: int
    end_frame: int

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


def _reject_constant(token: str) -> Any:
    raise ValueError(f"不允许非有限数值 {token}")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_relative_file(root: Path, value: Any, label: str, issues: list[str]) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        issues.append(f"{label}: 必须是非空的相对路径字符串")
        return None
    if os.path.isabs(value) or value.startswith("~"):
        issues.append(f"{label}: 必须是相对工程根目录的路径，不能使用绝对路径：{value!r}")
        return None
    candidate = root / value
    try:
        root_resolved = root.resolve()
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
        issues.append(f"{label}: 文件不存在：{value!r}（相对工程根目录 {root}）")
        return None
    if not is_file:
        issues.append(f"{label}: 不是普通文件：{value!r}")
        return None
    return resolved


def load_json(path: Path, label: str) -> Any:
    if not path.exists():
        raise VisualError(f"{label} 不存在：{path}")
    if not path.is_file():
        raise VisualError(f"{label} 不是文件：{path}")
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise VisualError(f"{label} 不是有效的 UTF-8 文本：{path}（{exc}）") from exc
    except OSError as exc:
        raise VisualError(f"{label} 读取失败：{path}（{exc}）") from exc
    try:
        return json.loads(raw, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise VisualError(
            f"{label} 不是有效的 JSON：第 {exc.lineno} 行第 {exc.colno} 列，{exc.msg}"
        ) from exc
    except ValueError as exc:
        raise VisualError(f"{label} 含无效数值：{exc}") from exc


def validate_timeline_data(root: Path, data: Any) -> list[str]:
    """Return every schema issue the visual module can correct or report."""
    if not isinstance(data, dict):
        return ["timeline.json: 顶层必须是 JSON 对象"]
    issues: list[str] = []
    unknown = sorted(set(data) - TIMELINE_KEYS)
    if unknown:
        issues.append("timeline.json: 未知字段 " + ", ".join(unknown))

    for key in ("title", "style", "direction"):
        if key not in data:
            issues.append(f"timeline.{key}: 缺少字段，必须是非空字符串")
        elif not _is_text(data[key]):
            issues.append(f"timeline.{key}: 必须是非空字符串")

    duration: float | None = None
    if "duration_s" not in data:
        issues.append("timeline.duration_s: 缺少字段，必须为正数秒")
    elif not _is_number(data["duration_s"]):
        issues.append("timeline.duration_s: 必须是有限数值秒")
    elif float(data["duration_s"]) <= 0:
        issues.append("timeline.duration_s: 必须大于 0 秒")
    else:
        duration = float(data["duration_s"])

    source_ids: set[str] = set()
    sources = data.get("sources")
    if "sources" not in data:
        issues.append("timeline.sources: 缺少字段，必须是非空数组")
    elif not isinstance(sources, list):
        issues.append("timeline.sources: 必须是数组，每项为 {id, path}")
    elif not sources:
        issues.append("timeline.sources: 不能为空，来源指向工程内原料")
    else:
        for index, item in enumerate(sources):
            label = f"timeline.sources[{index}]"
            if not isinstance(item, dict):
                issues.append(f"{label}: 必须是包含 id 和 path 的对象")
                continue
            extra = sorted(set(item) - SOURCE_KEYS)
            if extra:
                issues.append(f"{label}: 未知字段 {', '.join(extra)}")
            sid = item.get("id")
            if not _is_text(sid):
                issues.append(f"{label}.id: 必须是非空字符串")
            elif sid in source_ids:
                issues.append(f"{label}.id: 来源编号重复：{sid!r}")
            else:
                source_ids.add(sid)
            if "path" not in item:
                issues.append(f"{label}.path: 缺少相对工程根目录的素材路径")
            else:
                _check_relative_file(root, item.get("path"), f"{label}.path", issues)

    if "music" in data:
        _check_relative_file(root, data["music"], "timeline.music", issues)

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

    seen: set[str] = set()
    previous_end: float | None = None
    for index, shot in enumerate(shots):
        label = f"timeline.shots[{index}]"
        if not isinstance(shot, dict):
            issues.append(f"{label}: 必须是对象")
            previous_end = None
            continue
        extra = sorted(set(shot) - SHOT_KEYS)
        if extra:
            issues.append(f"{label}: 未知字段 {', '.join(extra)}")
        for key in ("purpose", "title", "text", "layout"):
            if key not in shot:
                issues.append(f"{label}.{key}: 缺少字段，必须是非空字符串")
            elif not isinstance(shot[key], str):
                issues.append(f"{label}.{key}: 必须是字符串")
            elif not shot[key].strip():
                issues.append(f"{label}.{key}: 不能为空")
        sid = shot.get("id")
        if not _is_text(sid):
            issues.append(f"{label}.id: 必须是非空字符串")
        elif sid in seen:
            issues.append(f"{label}.id: 镜头编号重复：{sid!r}")
        else:
            seen.add(sid)

        start = shot.get("start_s")
        end = shot.get("end_s")
        start_ok = _is_number(start)
        end_ok = _is_number(end)
        if not start_ok:
            issues.append(f"{label}.start_s: 必须是有限数值秒")
        if not end_ok:
            issues.append(f"{label}.end_s: 必须是有限数值秒")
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
                    f"{label}.end_s: 最后一镜必须结束于 duration_s={duration}（当前 {end_f}；改时长请重排镜头，不能硬裁或补空白）"
                )
            previous_end = end_f
        else:
            previous_end = None

        source_list = shot.get("source_ids")
        if "source_ids" not in shot:
            issues.append(f"{label}.source_ids: 缺少字段，必须是引用 sources 的字符串数组")
        elif not isinstance(source_list, list):
            issues.append(f"{label}.source_ids: 必须是字符串数组")
        else:
            for sindex, item in enumerate(source_list):
                if not _is_text(item):
                    issues.append(f"{label}.source_ids[{sindex}]: 必须是非空字符串")
                elif item not in source_ids:
                    issues.append(f"{label}.source_ids[{sindex}]: 来源编号 {item!r} 不在 sources 中")

        if "show_source" not in shot:
            issues.append(f"{label}.show_source: 缺少字段，必须是 true 或 false")
        elif not isinstance(shot.get("show_source"), bool):
            issues.append(f"{label}.show_source: 必须是布尔值 true 或 false")

        for key in ("image", "voice", "sfx"):
            if key in shot:
                _check_relative_file(root, shot[key], f"{label}.{key}", issues)
        if shot.get("layout") == "image" and not isinstance(shot.get("image"), str):
            issues.append(f"{label}.image: layout 为 image 时必须提供本地图片的相对路径")
    return issues


def parse_timeline(project_root: Path, data: Any) -> Project:
    root = Path(project_root).expanduser()
    issues = validate_timeline_data(root, data)
    if issues:
        raise VisualError("timeline.json 校验失败：\n" + "\n".join(f" - {item}" for item in issues))
    resolved_root = root.resolve()
    sources = []
    for item in data["sources"]:
        resolved = _check_relative_file(resolved_root, item["path"], "source.path", [])
        assert resolved is not None
        sources.append(Source(id=item["id"], path=item["path"], resolved_path=resolved))
    shots = []
    for index, item in enumerate(data["shots"]):
        image = item.get("image")
        shots.append(
            Shot(
                index=index,
                id=item["id"],
                start_s=float(item["start_s"]),
                end_s=float(item["end_s"]),
                purpose=item["purpose"],
                title=item["title"],
                text=item["text"],
                source_ids=tuple(item["source_ids"]),
                show_source=item["show_source"],
                layout=item["layout"],
                image=image,
            )
        )
    return Project(
        root=resolved_root,
        title=data["title"],
        duration_s=float(data["duration_s"]),
        style=data["style"],
        direction=data["direction"],
        sources=tuple(sources),
        shots=tuple(shots),
    )


def load_project(project_argument: str | os.PathLike[str]) -> Project:
    project_root = Path(project_argument).expanduser()
    if not project_root.exists():
        raise VisualError(f"工程目录不存在：{project_root}（请检查 PROJECT 路径）")
    if not project_root.is_dir():
        raise VisualError(f"工程路径不是目录：{project_root}")
    timeline_path = project_root / "timeline.json"
    data = load_json(timeline_path, "timeline.json")
    return parse_timeline(project_root, data)


def frame_spans(project: Project) -> tuple[FrameSpan, ...]:
    """Map seconds to contiguous frame ranges without drift or gaps."""
    total_frames = round(project.duration_s * FPS)
    if total_frames <= 0:
        raise VisualError("timeline.duration_s 太短，至少需要 1 帧（30 fps）")
    spans: list[FrameSpan] = []
    previous_end = 0
    for shot in project.shots:
        start_f = round(shot.start_s * FPS)
        end_f = round(shot.end_s * FPS)
        if end_f <= start_f:
            raise VisualError(
                f"镜头 {shot.id!r} 在 30 fps 下不足 1 帧（{shot.start_s:.3f}s -> {shot.end_s:.3f}s）；请给该镜留出可显示的时长"
            )
        if start_f != previous_end:
            raise VisualError(
                f"镜头 {shot.id!r} 按 30 fps 取整后与上一镜不连续（帧 {previous_end} -> {start_f}）；请检查切点秒数"
            )
        if end_f > total_frames:
            raise VisualError(f"镜头 {shot.id!r} 结束帧 {end_f} 超出总帧数 {total_frames}")
        spans.append(FrameSpan(shot.index, start_f, end_f))
        previous_end = end_f
    if previous_end != total_frames:
        raise VisualError(
            f"最后一镜结束帧 {previous_end} 与总时长帧数 {total_frames} 不一致；请让镜头覆盖完整 duration_s"
        )
    return tuple(spans)
