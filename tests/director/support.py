"""Self-made fixtures shared by director tests and the acceptance check.

Both stories are invented locally for verification. They are not derived from
any external project or user material.
"""

from __future__ import annotations

import copy
import json
import math
import sys
import wave
from array import array
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="9"><rect width="16" height="9" fill="#234"/></svg>\n'

# Real PCM WAV fixtures are generated into each temporary project at runtime. The
# durations keep the original pacing intent of the invented stories.
VOICE_DURATIONS = {
    "assets/voice/S1.wav": 2.890979,
    "assets/voice/S3.wav": 3.659743,
    "assets/voice/S4.wav": 4.236317,
    "assets/voice/S6.wav": 3.636154,
    "assets/voice/S9.wav": 3.851934,
    "assets/voice/S11.wav": 3.059581,
    "assets/voice/S12.wav": 4.236317,
    "assets/voice/S14.wav": 3.659743,
    "assets/voice/R1.wav": 3.08317,
    "assets/voice/R4.wav": 3.875523,
    "assets/voice/R7.wav": 3.851934,
    "assets/voice/R11.wav": 4.044126,
}

NIGHT_SOURCES = [{"id": f"S{i}", "path": f"raw/S{i}.txt"} for i in range(1, 15)]
NIGHT_BEATS = [
    {"purpose": "开场提问", "title": "灯还亮着", "text": "一座城市的夜间自习室", "layout": "title",
     "weight": 1.0, "voice": "assets/voice/S1.wav", "source_ids": ["S1"], "show_source": False},
    {"purpose": "观察空间", "title": "街角窗口", "text": "", "layout": "image",
     "weight": 1.0, "image": "assets/window.svg", "sfx": "翻书声", "source_ids": ["S2"], "show_source": False},
    {"purpose": "讲述者开场", "title": "值班员的第一晚", "text": "有人下班以后，才来这里坐下", "layout": "quote",
     "weight": 1.2, "voice": "assets/voice/S3.wav", "source_ids": ["S3"], "show_source": False},
    {"purpose": "数据证据", "title": "夜间到访变化", "text": "每天 40 人次，三个月后到 110 人次", "layout": "evidence",
     "weight": 1.4, "voice": "assets/voice/S4.wav", "show_source": True, "source_ids": ["S4"]},
    {"purpose": "人物侧写", "title": "备考的人", "text": "桌上摊着三本翻旧的练习册", "layout": "image",
     "weight": 1.0, "image": "assets/desk.svg", "source_ids": ["S5"], "show_source": False},
    {"purpose": "直接引语", "title": "她说", "text": "白天属于工作，夜里这两个小时属于自己", "layout": "quote",
     "weight": 1.5, "voice": "assets/voice/S6.wav", "source_ids": ["S6"], "show_source": False},
    {"purpose": "对比证据", "title": "两组登记", "text": "周末夜间 76 人次，工作日夜间 34 人次", "layout": "evidence",
     "weight": 1.1, "image": "assets/log.svg", "source_ids": ["S7"], "show_source": False},
    {"purpose": "过渡观察", "title": "雨夜", "text": "", "layout": "image",
     "weight": 0.8, "image": "assets/rain.svg", "sfx": "雨声渐起", "source_ids": ["S8"], "show_source": False},
    {"purpose": "转述现场", "title": "一盏台灯", "text": "管理员每晚多留一盏台灯", "layout": "quote",
     "weight": 1.0, "voice": "assets/voice/S9.wav", "source_ids": ["S9"], "show_source": False},
    {"purpose": "机制说明", "title": "怎么维持", "text": "街道提供场地，志愿者轮班值守", "layout": "evidence",
     "weight": 1.0, "show_source": True, "source_ids": ["S10"]},
    {"purpose": "外部声音", "title": "邻居的担心", "text": "灯光会不会影响楼上休息？", "layout": "quote",
     "weight": 0.9, "voice": "assets/voice/S11.wav", "source_ids": ["S11"], "show_source": False},
    {"purpose": "回应证据", "title": "遮光改造", "text": "十点后只留靠窗三排灯，加装遮光罩", "layout": "evidence",
     "weight": 1.1, "voice": "assets/voice/S12.wav", "source_ids": ["S12"], "show_source": False},
    {"purpose": "现场全景", "title": "十一点的窗", "text": "", "layout": "image",
     "weight": 1.3, "image": "assets/night.svg", "sfx": "钟声", "source_ids": ["S13"], "show_source": False},
    {"purpose": "收束", "title": "留一盏灯", "text": "城市睡着了，这扇窗还醒着", "layout": "closing",
     "weight": 1.6, "voice": "assets/voice/S14.wav", "source_ids": ["S14"], "show_source": False},
]

REPAIR_SOURCES = [{"id": f"R{i}", "path": f"raw/R{i}.txt"} for i in range(1, 12)]
REPAIR_BEATS = [
    {"purpose": "开场", "title": "坏掉的东西去哪", "text": "社区维修角每月开放两次", "layout": "title",
     "weight": 1.0, "voice": "assets/voice/R1.wav", "source_ids": ["R1"], "show_source": False},
    {"purpose": "现场", "title": "长桌排开", "text": "", "layout": "image",
     "weight": 1.0, "image": "assets/table.svg", "source_ids": ["R2"], "show_source": False},
    {"purpose": "证据", "title": "一年记录", "text": "全年维修 386 件小家电，七成重新使用", "layout": "evidence",
     "weight": 1.3, "show_source": True, "source_ids": ["R3"]},
    {"purpose": "引语", "title": "志愿者说", "text": "能修就不扔，是最省碳的循环", "layout": "quote",
     "weight": 1.2, "voice": "assets/voice/R4.wav", "source_ids": ["R4"], "show_source": False},
    {"purpose": "细节", "title": "螺丝盒", "text": "按大小分格的旧饼干盒", "layout": "image",
     "weight": 0.9, "image": "assets/screws.svg", "source_ids": ["R5"], "show_source": False},
    {"purpose": "证据", "title": "最难修的", "text": "密封胶圈老化的小家电占待修量的四成", "layout": "evidence",
     "weight": 1.1, "image": "assets/gasket.svg", "source_ids": ["R6"], "show_source": False},
    {"purpose": "困难", "title": "缺零件", "text": "型号停产以后，只能拆旧件替换", "layout": "quote",
     "weight": 1.0, "voice": "assets/voice/R7.wav", "source_ids": ["R7"], "show_source": False},
    {"purpose": "过渡", "title": "街坊排队", "text": "", "layout": "image",
     "weight": 0.9, "image": "assets/queue.svg", "sfx": "电钻轻响", "source_ids": ["R8"], "show_source": False},
    {"purpose": "机制", "title": "零件漂流箱", "text": "居民捐出旧机，拆下的可用件贴签入箱", "layout": "evidence",
     "weight": 1.1, "show_source": True, "source_ids": ["R9"]},
    {"purpose": "现场", "title": "修好那一刻", "text": "", "layout": "image",
     "weight": 1.3, "image": "assets/light.svg", "source_ids": ["R10"], "show_source": False},
    {"purpose": "收束", "title": "延长一件物品的寿命", "text": "少买一件，也是参与", "layout": "closing",
     "weight": 1.5, "voice": "assets/voice/R11.wav", "source_ids": ["R11"], "show_source": False},
]


def brief_payload(topic: str = "night_study", duration_s: float = 150.0) -> dict[str, Any]:
    if topic == "night_study":
        return {
            "title": "夜里还亮着的窗",
            "goal": "让观众看见夜间自习室如何被一群普通人维持",
            "duration_s": duration_s,
            "style": "克制的城市观察，短句大字配现场图",
            "requirements": "证据单独成镜并显示出处；引语不配无关照片",
            "direction": "先提问，再进入现场与证据，最后落在留灯的人",
            "sources": copy.deepcopy(NIGHT_SOURCES),
            "beats": copy.deepcopy(NIGHT_BEATS),
            "music": "低音钢琴缓慢铺底",
        }
    if topic == "repair_cafe":
        return {
            "title": "修好那一刻",
            "goal": "解释社区维修角怎样让旧家电重新被使用",
            "duration_s": duration_s,
            "style": "明亮的手作纪录感",
            "requirements": "数字必须带出处索引但不都显示",
            "direction": "从坏掉的东西去哪开始，经过维修记录与缺件困难，收在修好那一刻",
            "sources": copy.deepcopy(REPAIR_SOURCES),
            "beats": copy.deepcopy(REPAIR_BEATS),
        }
    raise ValueError(topic)


def brief_assets(brief: dict[str, Any]) -> list[str]:
    paths = [source["path"] for source in brief["sources"]]
    for key in ("image", "voice"):
        paths += [beat[key] for beat in brief["beats"] if isinstance(beat, dict) and isinstance(beat.get(key), str) and beat[key].strip()]
    return paths


def write_wav(path: str | Path, duration_s: float, *, sample_rate: int = 48000, tone_hz: float | None = None, amplitude: float = 0.05) -> Path:
    """Write a real 48 kHz stereo 16-bit PCM WAV of the requested duration."""
    path = Path(path)
    frames = round(duration_s * sample_rate)
    if frames <= 0:
        raise ValueError("WAV duration must cover at least one frame")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        if tone_hz is None:
            handle.writeframes(b"\x00\x00" * (2 * frames))
        else:
            samples = array("h")
            scale = 32767.0 * amplitude
            for i in range(frames):
                value = int(round(scale * math.sin(2.0 * math.pi * tone_hz * i / sample_rate)))
                samples.append(value)
                samples.append(value)
            if sys.byteorder == "big":
                samples.byteswap()
            handle.writeframes(samples.tobytes())
    return path


def make_project(
    base_dir: str | Path,
    brief: dict[str, Any],
    name: str = "project",
    *,
    voice_durations: dict[str, float] | None = None,
) -> Path:
    """Create a project directory with brief.json and local assets.

    Voice entries are relative audio paths backed by real PCM WAV files written
    into the temporary project at runtime (no binary fixtures in the commit).
    """
    project = Path(base_dir) / name
    project.mkdir(parents=True, exist_ok=True)
    (project / "brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    durations = {**VOICE_DURATIONS, **(voice_durations or {})}
    for rel in brief_assets(brief):
        if Path(rel).is_absolute():
            continue
        asset = project / rel
        asset.parent.mkdir(parents=True, exist_ok=True)
        if rel in durations:
            write_wav(asset, durations[rel])
        elif asset.suffix.lower() == ".svg":
            asset.write_text(SVG, encoding="utf-8")
        elif not asset.exists():
            asset.write_text(f"self-made fixture for {rel}\n", encoding="utf-8")
    return project


def single_beat(layout: str, **overrides: Any) -> dict[str, Any]:
    beat: dict[str, Any] = {
        "purpose": "说明一个点",
        "title": "短标题",
        "text": "一句短文案。",
        "source_ids": ["S1"],
        "show_source": False,
        "layout": layout,
        "weight": 1.0,
    }
    if layout == "image":
        beat["image"] = "assets/pic.svg"
    beat.update(overrides)
    return beat


def single_brief(layout: str, duration_s: float = 6.0, **beat_overrides: Any) -> dict[str, Any]:
    return {
        "title": "单个镜头样例",
        "goal": "核对单一版式的时间下限与上限",
        "duration_s": duration_s,
        "style": "素色",
        "requirements": "",
        "direction": "只说明一个点",
        "sources": [{"id": "S1", "path": "raw/note.txt"}],
        "beats": [single_beat(layout, **beat_overrides)],
    }


def make_single_project(base_dir: str | Path, layout: str, duration_s: float = 6.0, name: str = "project", **beat_overrides: Any) -> Path:
    return make_project(base_dir, single_brief(layout, duration_s, **beat_overrides), name=name)


def timeline_problems(timeline: Any, brief: dict[str, Any]) -> list[str]:
    """Check the timeline contract against the brief without trusting the planner."""
    problems: list[str] = []
    if not isinstance(timeline, dict):
        return ["timeline 顶层不是对象"]
    for key in ("title", "duration_s", "style", "direction", "sources", "shots"):
        if key not in timeline:
            problems.append(f"timeline 缺少字段 {key}")
    if timeline.get("title") != brief.get("title"):
        problems.append("timeline.title 与 brief 不一致")
    if timeline.get("style") != brief.get("style"):
        problems.append("timeline.style 与 brief 不一致")
    if timeline.get("direction") != brief.get("direction"):
        problems.append("timeline.direction 与 brief 不一致")
    if timeline.get("duration_s") != brief.get("duration_s"):
        problems.append("timeline.duration_s 与 brief 不一致")
    expected_sources = [{"id": s.get("id"), "path": s.get("path")} for s in brief.get("sources", [])]
    if timeline.get("sources") != expected_sources:
        problems.append("timeline.sources 与 brief.sources 不是同一份来源索引")
    if "music" in brief:
        if timeline.get("music") != brief["music"]:
            problems.append("timeline.music 未保留 brief.music")
    elif "music" in timeline:
        problems.append("brief 没有 music 时 timeline 不应有不存在的 music")

    shots = timeline.get("shots")
    beats = brief.get("beats", [])
    if not isinstance(shots, list):
        return problems + ["timeline.shots 不是数组"]
    if len(shots) != len(beats):
        problems.append(f"镜头数 {len(shots)} 与 beats 数 {len(beats)} 不一致")
    known_sources = {s.get("id") for s in brief.get("sources", []) if isinstance(s, dict)}
    seen_ids: set[str] = set()
    cursor = 0.0
    for i, shot in enumerate(shots):
        loc = f"shots[{i}]"
        if not isinstance(shot, dict):
            problems.append(f"{loc} 不是对象")
            continue
        for key in ("id", "start_s", "end_s", "purpose", "title", "text", "source_ids", "show_source", "layout"):
            if key not in shot:
                problems.append(f"{loc} 缺少字段 {key}")
        sid = shot.get("id")
        if not isinstance(sid, str) or not sid:
            problems.append(f"{loc}.id 必须是非空字符串")
        elif sid in seen_ids:
            problems.append(f"{loc}.id 重复: {sid}")
        else:
            seen_ids.add(sid)
        start, end = shot.get("start_s"), shot.get("end_s")
        if not isinstance(start, (int, float)) or isinstance(start, bool) or not isinstance(end, (int, float)) or isinstance(end, bool):
            problems.append(f"{loc} 起止秒数必须是数值")
            continue
        if abs(start - cursor) > 1e-6:
            problems.append(f"{loc}.start_s={start} 与上一镜结束 {cursor} 不连续")
        if end <= start:
            problems.append(f"{loc} end_s 必须大于 start_s")
        cursor = end
        if i < len(beats):
            beat = beats[i]
            for key in ("purpose", "title", "text", "layout", "show_source"):
                if shot.get(key) != beat.get(key):
                    problems.append(f"{loc}.{key} 与 brief.beats[{i}] 不一致")
            if shot.get("source_ids") != beat.get("source_ids"):
                problems.append(f"{loc}.source_ids 与 brief.beats[{i}] 不一致")
            for key in ("image", "voice", "sfx"):
                if key in beat:
                    if shot.get(key) != beat[key]:
                        problems.append(f"{loc}.{key} 未按 brief 保留")
                elif key in shot:
                    problems.append(f"{loc}.{key} 在 brief 中省略时不应出现")
        ids = shot.get("source_ids")
        if not isinstance(ids, list) or not ids:
            problems.append(f"{loc}.source_ids 必须是非空数组")
        else:
            for ref in ids:
                if ref not in known_sources:
                    problems.append(f"{loc}.source_ids 引用了未登记来源 {ref}")
        if type(shot.get("show_source")) is not bool:
            problems.append(f"{loc}.show_source 必须是布尔值")
    target = brief.get("duration_s")
    if isinstance(target, (int, float)) and not isinstance(target, bool):
        if abs(cursor - target) > 1e-6:
            problems.append(f"末镜结束 {cursor} 不等于 duration_s={target}")
        total = sum(float(s.get("end_s", 0)) - float(s.get("start_s", 0)) for s in shots if isinstance(s, dict))
        if abs(total - target) > 1e-6:
            problems.append(f"镜头时长合计 {total} 不等于 duration_s={target}")
    return problems
