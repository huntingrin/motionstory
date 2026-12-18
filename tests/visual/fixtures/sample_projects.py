"""Build self-made, non-private motionstory visual sample projects."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

FIXTURE_ASSETS = Path(__file__).resolve().parent / "assets"


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _copy_assets(project: Path, names: list[str]) -> None:
    target = project / "assets"
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copy2(FIXTURE_ASSETS / name, target / name)


def _shot(
    index: int,
    start: float,
    end: float,
    *,
    purpose: str,
    title: str,
    text: str,
    layout: str,
    source_ids: list[str],
    show_source: bool,
    image: str | None = None,
) -> dict:
    shot = {
        "id": f"s{index:02d}",
        "start_s": round(start, 3),
        "end_s": round(end, 3),
        "purpose": purpose,
        "title": title,
        "text": text,
        "source_ids": source_ids,
        "show_source": show_source,
        "layout": layout,
    }
    if image is not None:
        shot["image"] = image
    return shot


def write_showcase(project: Path) -> Path:
    """Editorial 72-second sample spanning all five core layouts and local images."""
    project = Path(project)
    project.mkdir(parents=True, exist_ok=False)
    _copy_assets(project, ["wide_avenue.png", "bookshop_portrait.png", "bench_square.png", "mailbox_portrait.png"])
    (project / "materials").mkdir(parents=True, exist_ok=True)
    (project / "materials" / "night_notes.txt").write_text(
        "自制夜行手记。用于 motionstory visual 的本地验收样例，不含任何真实人物、机构或私有材料。\n",
        encoding="utf-8",
    )
    durations = [
        ("title", "交代主题与邀请", "下班以后，把街道还给脚步。", "一封写给晚归者的城市夜行小记。", ["夜灯手记"], True, None),
        ("image", "傍晚街景开场", "六点零五分", "天色刚暗，街角的第一盏灯亮了。", ["自制街景插画"], True, "assets/wide_avenue.png"),
        ("quote", "摊主的口述", "修鞋摊的周师傅说", "“灯亮着，是让晚回来的人知道，还有人等他收摊。”", ["夜灯手记"], True, None),
        ("evidence", "步行时间对照", "17 分钟", "从地铁口走到家，过去总是低头赶路。\n这一次，我把手机收进了口袋。", ["夜灯手记"], True, None),
        ("image", "书店橱窗的灯", "转角书店", "橱窗里留着一盏小灯，\n店主说，是给夜读的人看的。", ["夜灯手记"], True, "assets/bookshop_portrait.png"),
        ("quote", "夜读人的引文，隐藏出处但保留引文", "一位夜读的人", "“原来慢下来，不是落后，\n是把沿途的人重新看见。”", ["夜灯手记"], False, None),
        ("evidence", "不带导航的观察结果，隐藏出处", "三个路口，七盏灯", "不用导航的十分钟里，\n我记住了每一处转弯。", ["夜灯手记"], False, None),
        ("image", "长椅与风声", "长椅上的十分钟", "没有消息提醒，\n只有风翻动树叶的声音。", ["自制街景插画"], True, "assets/bench_square.png"),
        ("evidence", "旧信箱的证据图", "一只旧信箱", "它早已不通邮，\n却还替这条街收着落叶。", ["自制街景插画"], True, "assets/mailbox_portrait.png"),
        ("closing", "温柔收束与行动邀请", "今晚，换一条路回家。", "不必走得更远，\n只要愿意抬头看看。", ["夜灯手记"], True, None),
    ]
    lengths = [7.4, 5.6, 7.8, 8.8, 7.2, 7.4, 7.4, 6.9, 6.4, 6.9]
    shots = []
    cursor = 0.0
    for i, ((layout, purpose, title, text, sources, show, image), length) in enumerate(zip(durations, lengths)):
        start, end = cursor, cursor + length
        shots.append(
            _shot(i + 1, start, end, purpose=purpose, title=title, text=text, layout=layout, source_ids=sources, show_source=show, image=image)
        )
        cursor = end
    timeline = {
        "title": "下班以后，把街道还给脚步",
        "duration_s": round(cursor, 3),
        "style": "编辑纸本 · 暖纸红白黑 · 城市夜行观察",
        "direction": "先给晚归者一封邀请，再以街灯、口述、时间对照和书店证据递进，最后回到一条可走的回家路。",
        "sources": [
            {"id": "夜灯手记", "path": "materials/night_notes.txt"},
            {"id": "自制街景插画", "path": "assets/wide_avenue.png"},
        ],
        "shots": shots,
    }
    _write(project / "timeline.json", timeline)
    return project


def write_duration_variant(project: Path, *, variant: str) -> Path:
    """Same copy and three shots at two different total lengths; visual must re-pace."""
    if variant not in ("short", "long"):
        raise ValueError("variant must be short or long")
    project = Path(project)
    project.mkdir(parents=True, exist_ok=False)
    (project / "materials").mkdir(parents=True, exist_ok=True)
    (project / "materials" / "note.txt").write_text(
        "自制时长对照材料。仅用于核对改时长后的画面节奏与完整呈现。\n", encoding="utf-8"
    )
    lengths = [6.2, 4.4, 5.2] if variant == "short" else [7.2, 5.2, 6.0]
    beats = [
        ("title", "开场", "把一天，还给自己。", "时长改变，只重排节奏与切点。", True),
        ("quote", "引文", "一位读者说", "“慢一点，才看得清。”", False),
        ("closing", "收束", "今晚，换一条路回家。", "不必走得更远。", True),
    ]
    shots = []
    cursor = 0.0
    for i, ((layout, purpose, title, text, show), length) in enumerate(zip(beats, lengths)):
        start, end = cursor, cursor + length
        shots.append(
            _shot(i + 1, start, end, purpose=purpose, title=title, text=text, layout=layout, source_ids=["时长对照手记"], show_source=show)
        )
        cursor = end
    timeline = {
        "title": "把一天，还给自己",
        "duration_s": round(cursor, 3),
        "style": "编辑纸本 · 暖纸红白黑",
        "direction": "同一份文案与镜头顺序，用两种片长检查动画和停留时间是否随秒数重排。",
        "sources": [{"id": "时长对照手记", "path": "materials/note.txt"}],
        "shots": shots,
    }
    _write(project / "timeline.json", timeline)
    return project


def write_noir(project: Path) -> Path:
    """Dark tech sample: long Chinese title, portrait/square local image, closing with image."""
    project = Path(project)
    project.mkdir(parents=True, exist_ok=False)
    _copy_assets(project, ["circuit_square.png", "bookshop_portrait.png"])
    (project / "materials").mkdir(parents=True, exist_ok=True)
    (project / "materials" / "lab_notes.txt").write_text(
        "自制测试记录。仅为 motionstory visual 的风格与长标题样例，不是真实产品数据。\n",
        encoding="utf-8",
    )
    data = [
        ("title", "深色科技开场与长标题", "当一条街开始学会慢下来，城市才真正有了温度。", "一次关于速度与注意力的本地样例观察。", ["夜行实验室"], True, None, 10.2),
        ("evidence", "响应时间证据页", "0.8 秒", "在本地样例测试里，\n一次响应不到一秒。", ["夜行实验室"], True, None, 6.0),
        ("quote", "设计者长引文，隐藏出处", "设计者手记", "“看不见的系统，才最需要被认真对待；\n每一次安静的响应，都是有人在幕后把细节做完。”", ["夜行实验室"], False, None, 11.0),
        ("closing", "带本地图的收束", "把复杂，留在幕后。", "现在，试着按一次。", ["自制测试记录"], True, "assets/circuit_square.png", 5.2),
    ]
    shots = []
    cursor = 0.0
    for i, (layout, purpose, title, text, sources, show, image, length) in enumerate(data):
        start, end = cursor, cursor + length
        shots.append(_shot(i + 1, start, end, purpose=purpose, title=title, text=text, layout=layout, source_ids=sources, show_source=show, image=image))
        cursor = end
    timeline = {
        "title": "把复杂，留在幕后",
        "duration_s": round(cursor, 3),
        "style": "深色 科技 极简 noir",
        "direction": "先承认城市的复杂，再用一条本地测试记录和设计者引文把注意力带回看不见的细节。",
        "sources": [
            {"id": "夜行实验室", "path": "materials/lab_notes.txt"},
            {"id": "自制测试记录", "path": "assets/circuit_square.png"},
        ],
        "shots": shots,
    }
    _write(project / "timeline.json", timeline)
    return project
