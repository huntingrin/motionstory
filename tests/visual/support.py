"""Shared helpers for visual unit tests. Only self-made materials are used."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

VISUAL_TEST_DIR = Path(__file__).resolve().parent
REPO_ROOT = VISUAL_TEST_DIR.parents[1]
if str(VISUAL_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(VISUAL_TEST_DIR))


def write_material_project(root: Path, timeline: dict, extra_files: dict[str, str] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "materials").mkdir(parents=True, exist_ok=True)
    if not (root / "materials" / "note.txt").exists():
        (root / "materials" / "note.txt").write_text("自制测试材料，不含私有内容。\n", encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (root / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return root


def make_shot(
    shot_id: str,
    start_s: float,
    end_s: float,
    *,
    title: str = "标题",
    text: str = "正文",
    layout: str = "title",
    show_source: bool = True,
    source_ids: list[str] | None = None,
    image: str | None = None,
    purpose: str = "测试叙事段",
) -> dict:
    shot = {
        "id": shot_id,
        "start_s": start_s,
        "end_s": end_s,
        "purpose": purpose,
        "title": title,
        "text": text,
        "source_ids": ["自制手记"] if source_ids is None else source_ids,
        "show_source": show_source,
        "layout": layout,
    }
    if image is not None:
        shot["image"] = image
    return shot


def make_timeline(shots: list[dict], *, duration_s: float | None = None, style: str = "红白黑 编辑 杂志", title: str = "视觉测试样片", direction: str = "先提出，再收束", sources: list[dict] | None = None) -> dict:
    if duration_s is None:
        duration_s = float(shots[-1]["end_s"]) if shots else 1.0
    return {
        "title": title,
        "duration_s": duration_s,
        "style": style,
        "direction": direction,
        "sources": [{"id": "自制手记", "path": "materials/note.txt"}] if sources is None else sources,
        "shots": copy.deepcopy(shots),
    }


def run_visual(project: Path, output: Path, *, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "visual", str(project), str(output)],
        cwd=str(REPO_ROOT), env=env, text=True, capture_output=True, check=False,
    )


def box_overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    """Both boxes are inclusive-exclusive edges: (left, top, right, bottom)."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1
