"""Brief data shapes and boundary validation.

`brief.json` is authored by an assistant and confirmed by the user through the
CLI. The director only reads a filled brief. It never edits the brief, never
fills in user decisions and never records confirmation.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import DirectorError
from .media import AudioDurationError, measure_audio_duration_s

OPTIONAL_BEAT_FIELDS = ("image", "voice", "sfx")


@dataclass(frozen=True)
class Source:
    id: str
    path: str


@dataclass(frozen=True)
class Beat:
    index: int
    purpose: str
    title: str
    text: str
    source_ids: tuple[str, ...]
    show_source: bool
    layout: str
    weight: float
    image: str | None = None
    voice: str | None = None
    sfx: str | None = None
    voice_duration_s: float | None = None

    def __post_init__(self) -> None:
        if self.voice is None:
            if self.voice_duration_s is not None:
                raise ValueError("Beat.voice_duration_s 不能脱离 voice 存在")
        elif (
            self.voice_duration_s is None
            or not math.isfinite(self.voice_duration_s)
            or self.voice_duration_s <= 0
        ):
            raise ValueError("Beat.voice 必须携带实测的 voice_duration_s（秒，正数）")


@dataclass(frozen=True)
class Brief:
    title: str
    goal: str
    duration_s: float
    style: str
    requirements: str
    direction: str
    sources: tuple[Source, ...]
    beats: tuple[Beat, ...]
    music: str | None = None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _resolve_asset(project_root: Path, raw: str, loc: str, issues: list[str]) -> Path | None:
    """Return the resolved project file, or record an issue and return None."""
    if not raw.strip():
        issues.append(f"{loc} 不能为空字符串")
        return None
    candidate_rel = Path(raw)
    if candidate_rel.is_absolute() or raw.startswith("~"):
        issues.append(f"{loc} 必须是相对工程根目录的素材路径，不能是绝对路径或 ~ 路径: {raw}")
        return None
    resolved = (project_root / candidate_rel).resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError:
        issues.append(f"{loc} 素材路径不能跳出工程根目录: {raw}")
        return None
    if not resolved.is_file():
        issues.append(f"{loc} 指向的本地素材不存在或不是文件: {raw}")
        return None
    return resolved


def _validate_sources(
    data: dict[str, Any], project_root: Path, issues: list[str]
) -> tuple[list[Source], bool, set[str]]:
    """Return valid sources, whether the id index can be trusted, and known ids."""
    if "sources" not in data:
        issues.append("brief.json 缺少字段 sources（本地原料数组）；请先读取真实原料并登记 id 与相对路径")
        return [], False, set()
    raw_sources = data["sources"]
    if not isinstance(raw_sources, list):
        issues.append("brief.json 字段 sources 必须是数组")
        return [], False, set()
    if not raw_sources:
        issues.append("brief.json 字段 sources 不能为空：至少需要一项工程内的本地原料")
        return [], False, set()

    sources: list[Source] = []
    seen_ids: set[str] = set()
    known_ids: set[str] = set()
    id_index_ready = True
    for j, item in enumerate(raw_sources):
        loc = f"sources[{j}]"
        if not isinstance(item, dict):
            issues.append(f"{loc} 必须是含 id 与 path 的对象")
            id_index_ready = False
            continue
        sid = item.get("id")
        spath = item.get("path")
        local_ok = True
        if "id" not in item:
            issues.append(f"{loc} 缺少字段 id（字符串）")
            id_index_ready = False
            local_ok = False
        elif not _non_empty_string(sid):
            issues.append(f"{loc}.id 必须是非空字符串")
            id_index_ready = False
            local_ok = False
        elif sid in seen_ids:
            issues.append(f"{loc}.id 与其他原料重复: {sid}")
            id_index_ready = False
            local_ok = False
        else:
            seen_ids.add(sid)
            known_ids.add(sid)
        if "path" not in item:
            issues.append(f"{loc} 缺少字段 path（相对工程根目录的素材路径）")
            local_ok = False
        elif not isinstance(spath, str):
            issues.append(f"{loc}.path 必须是字符串")
            local_ok = False
        else:
            before = len(issues)
            _resolve_asset(project_root, spath, f"{loc}.path", issues)
            if len(issues) != before:
                local_ok = False
        if local_ok and sid is not None:
            sources.append(Source(id=sid, path=spath))
    return sources, id_index_ready, known_ids


def _validate_beat(
    item: Any,
    i: int,
    project_root: Path,
    voice_cache: dict[Path, float],
    source_ids: set[str],
    check_source_refs: bool,
    issues: list[str],
) -> Beat | None:
    loc = f"beats[{i}]"
    if not isinstance(item, dict):
        issues.append(f"{loc} 必须是 JSON 对象")
        return None

    before = len(issues)
    text_values: dict[str, str | None] = {}
    for key in ("purpose", "title", "text"):
        if key not in item:
            issues.append(f"{loc} 缺少字段 {key}（字符串）")
            text_values[key] = None
        elif not isinstance(item[key], str):
            issues.append(f"{loc}.{key} 必须是字符串")
            text_values[key] = None
        else:
            text_values[key] = item[key]

    layout = item.get("layout")
    if "layout" not in item:
        issues.append(f"{loc} 缺少字段 layout（字符串，可用 title/quote/evidence/image/closing 或扩展版式）")
        layout = None
    elif not _non_empty_string(layout):
        issues.append(f"{loc}.layout 必须是非空字符串")
        layout = None

    purpose = text_values["purpose"]
    if purpose is not None and not purpose.strip():
        issues.append(f"{loc}.purpose 不能为空：每镜需要明确的叙事目的")

    title = text_values["title"]
    text = text_values["text"]

    raw_ids = item.get("source_ids")
    parsed_ids: tuple[str, ...] | None = None
    if "source_ids" not in item:
        issues.append(f"{loc} 缺少字段 source_ids（来源 id 字符串数组）")
    elif not isinstance(raw_ids, list):
        issues.append(f"{loc}.source_ids 必须是字符串数组")
    elif not raw_ids:
        issues.append(f"{loc}.source_ids 不能为空：每镜至少引用一项已登记的原料")
    else:
        ids_ok = True
        cleaned: list[str] = []
        for k, sid in enumerate(raw_ids):
            if not _non_empty_string(sid):
                issues.append(f"{loc}.source_ids[{k}] 必须是非空字符串")
                ids_ok = False
                continue
            cleaned.append(sid)
            if check_source_refs and sid not in source_ids:
                issues.append(f"{loc}.source_ids[{k}] 引用了 sources 中不存在的来源 id: {sid}")
                ids_ok = False
        if ids_ok:
            parsed_ids = tuple(cleaned)

    show_source = item.get("show_source")
    if "show_source" not in item:
        issues.append(f"{loc} 缺少字段 show_source（布尔；是否在画面显示出处，与 source_ids 分开控制）")
        show_source_ok = False
    elif type(show_source) is not bool:
        issues.append(f"{loc}.show_source 必须是布尔值 true 或 false")
        show_source_ok = False
    else:
        show_source_ok = True

    weight = item.get("weight")
    weight_ok = True
    if "weight" not in item:
        issues.append(f"{loc} 缺少字段 weight（正数值）")
        weight_ok = False
    elif not _is_number(weight):
        issues.append(f"{loc}.weight 必须是有限数值")
        weight_ok = False
    elif weight <= 0:
        issues.append(f"{loc}.weight 必须大于 0，当前为 {weight}")
        weight_ok = False

    optional: dict[str, str | None] = {name: None for name in OPTIONAL_BEAT_FIELDS}
    voice_duration_s: float | None = None
    for name in OPTIONAL_BEAT_FIELDS:
        if name not in item:
            continue
        value = item[name]
        if not isinstance(value, str):
            issues.append(f"{loc}.{name} 提供时必须是字符串；不需要请省略该可选字段")
            continue
        if not value.strip():
            issues.append(f"{loc}.{name} 提供时不能为空字符串；不需要请省略该可选字段")
            continue
        if name == "image":
            if _resolve_asset(project_root, value, f"{loc}.image", issues) is None:
                continue
        elif name == "voice":
            resolved_voice = _resolve_asset(project_root, value, f"{loc}.voice", issues)
            if resolved_voice is None:
                continue
            if resolved_voice not in voice_cache:
                try:
                    voice_cache[resolved_voice] = measure_audio_duration_s(resolved_voice)
                except AudioDurationError as exc:
                    issues.append(f"{loc}.voice 无法测量真实音频时长: {value}（{exc}）")
                    continue
            voice_duration_s = voice_cache[resolved_voice]
        optional[name] = value

    if layout == "image" and "image" not in item:
        issues.append(f"{loc}.image 缺失：layout 为 image 时必须提供工程内图片路径")

    if len(issues) != before:
        return None
    if parsed_ids is None or not show_source_ok or not weight_ok or layout is None:
        return None
    if purpose is None or title is None or text is None:
        return None
    return Beat(
        index=i,
        purpose=purpose,
        title=title,
        text=text,
        source_ids=parsed_ids,
        show_source=show_source,
        layout=layout,
        weight=float(weight),
        image=optional["image"],
        voice=optional["voice"],
        sfx=optional["sfx"],
        voice_duration_s=voice_duration_s,
    )


def parse_brief(data: Any, project_root: Path) -> Brief:
    """Validate a decoded brief.json object and return the typed Brief."""
    issues: list[str] = []
    if not isinstance(data, dict):
        raise DirectorError("brief.json 顶层必须是 JSON 对象")

    top_text: dict[str, str | None] = {}
    for key, allow_empty in (("title", False), ("goal", False), ("style", False), ("requirements", True), ("direction", False)):
        if key not in data:
            issues.append(f"brief.json 缺少字段 {key}（字符串）")
            top_text[key] = None
        elif not isinstance(data[key], str):
            issues.append(f"brief.json 字段 {key} 必须是字符串")
            top_text[key] = None
        elif not allow_empty and not data[key].strip():
            issues.append(f"brief.json 字段 {key} 不能为空")
            top_text[key] = None
        else:
            top_text[key] = data[key]

    duration: float | None = None
    if "duration_s" not in data:
        issues.append("brief.json 缺少字段 duration_s（用户指定的总时长，秒，正数值）")
    elif not _is_number(data["duration_s"]):
        issues.append("brief.json 字段 duration_s 必须是有限数值（秒）")
    elif data["duration_s"] <= 0:
        issues.append(f"brief.json 字段 duration_s 必须大于 0，当前为 {data['duration_s']}")
    else:
        duration = float(data["duration_s"])

    music: str | None = None
    if "music" in data:
        if not _non_empty_string(data["music"]):
            issues.append("brief.json 可选字段 music 提供时必须是非空字符串")
        else:
            music = data["music"]

    sources, source_index_ready, known_source_ids = _validate_sources(data, project_root, issues)

    beats: list[Beat] = []
    if "beats" not in data:
        issues.append("brief.json 缺少字段 beats（助手编排的叙事段落数组）")
    elif not isinstance(data["beats"], list):
        issues.append("brief.json 字段 beats 必须是数组")
    elif not data["beats"]:
        issues.append("brief.json 字段 beats 不能为空：确认方案后请填写助手编排的叙事段落")
    else:
        voice_cache: dict[Path, float] = {}
        for i, item in enumerate(data["beats"]):
            beat = _validate_beat(item, i, project_root, voice_cache, known_source_ids, source_index_ready, issues)
            if beat is not None:
                beats.append(beat)

    if issues:
        raise DirectorError(issues)
    if duration is None or any(top_text[key] is None for key in ("title", "goal", "style", "requirements", "direction")):
        raise DirectorError("brief.json 校验未通过，请检查上述字段")
    if len(beats) != len(data["beats"]):
        raise DirectorError("brief.json 部分 beats 校验未通过，请检查上述字段")
    return Brief(
        title=top_text["title"],  # type: ignore[arg-type]
        goal=top_text["goal"],  # type: ignore[arg-type]
        duration_s=duration,
        style=top_text["style"],  # type: ignore[arg-type]
        requirements=top_text["requirements"],  # type: ignore[arg-type]
        direction=top_text["direction"],  # type: ignore[arg-type]
        sources=tuple(sources),
        beats=tuple(beats),
        music=music,
    )


def load_brief(project_dir: str | Path) -> Brief:
    """Read PROJECT/brief.json as UTF-8 and validate it against the project root."""
    root = Path(project_dir)
    if not root.exists():
        raise DirectorError(f"工程目录不存在: {root}")
    if not root.is_dir():
        raise DirectorError(f"工程路径不是目录: {root}")
    root = root.resolve()
    brief_path = root / "brief.json"
    if not brief_path.is_file():
        raise DirectorError(f"缺少创作草案 {brief_path}：请先运行 brief 步骤生成并编辑 brief.json")
    try:
        raw = brief_path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DirectorError(f"brief.json 不是合法 UTF-8: {exc}") from exc
    except OSError as exc:
        raise DirectorError(f"无法读取 {brief_path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DirectorError(f"brief.json 不是合法 JSON: 第 {exc.lineno} 行第 {exc.colno} 列 {exc.msg}") from exc
    return parse_brief(data, root)
