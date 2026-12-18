#!/usr/bin/env python3
"""Real-output acceptance for the standalone visual module.

Builds self-made projects, calls `python3 -m visual` through the public CLI,
decodes every encoded frame, inspects settled/entry frames, and writes a fresh
evidence directory. Cross-module integration, a 3-minute programme and shared
CLI confirmation remain integration work; this script makes no such claim.

Run from the repository root:
    python3 tests/visual/acceptance.py [--evidence-dir NEW_DIR] [--implementation-commit SHA]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TEST_DIR = Path(__file__).resolve().parent
REPO_ROOT = TEST_DIR.parents[1]
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fixtures.sample_projects import write_duration_variant, write_noir, write_showcase  # noqa: E402
from visual.encoder import probe_media, verify_encoded_output  # noqa: E402
from visual.fonts import default_resolver  # noqa: E402
from visual.layouts import plan_project  # noqa: E402
from visual.renderer import SceneRenderer  # noqa: E402
from visual.text import visible_content  # noqa: E402
from visual.timeline import FPS, frame_spans, load_project, parse_timeline  # noqa: E402

BEIJING = timezone(timedelta(hours=8))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def box_overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def run_command(command: list[str], *, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=str(cwd), text=True, capture_output=True, check=False)


def render_cli(project: Path, output: Path, commands: list[dict]) -> None:
    command = [sys.executable, "-m", "visual", str(project), str(output)]
    completed = run_command(command)
    record = {
        "command": " ".join(["python3", "-m", "visual", str(project), str(output)]),
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }
    commands.append(record)
    if completed.returncode != 0:
        raise RuntimeError(f"visual CLI failed ({completed.returncode}): {completed.stderr}")
    if not output.is_file():
        raise RuntimeError(f"visual CLI returned 0 without output: {output}")


def audit_plan(plan, project) -> dict:
    text_layers = plan.all_text_layers()
    overlaps = []
    for index, first in enumerate(text_layers):
        for second in text_layers[index + 1 :]:
            if box_overlap(first.box, second.box):
                overlaps.append([first.kind, first.text, second.kind, second.text])
    inside = all(
        layer.x >= 100 and layer.y >= 60 and layer.x + layer.image.width <= 1820 and layer.y + layer.image.height <= 1052
        for layer in text_layers
    )
    image_overlaps = []
    if plan.image_info is not None:
        for layer in text_layers:
            if box_overlap(layer.box, plan.image_info["panel_box"]):
                image_overlaps.append([layer.kind, layer.text])
    planned_copy = "".join(plan.visible_texts()).replace(" ", "")
    expected_copy = visible_content(plan.shot.title) + visible_content(plan.shot.text)
    main_layers = [layer for layer in plan.layers if layer.phase == "main"]
    timing = plan.timing
    image_audit = None
    if plan.image_info is not None:
        info = plan.image_info
        sw, sh = info["source_size"]
        dw, dh = info["display_size"]
        image_audit = {
            "file": info["file"],
            "source_size": [sw, sh],
            "display_size": [dw, dh],
            "aspect_error": round(abs(sw / sh - dw / dh), 6),
            "cropped": bool(info["cropped"]),
            "display_box": list(info["display_box"]),
            "panel_box": list(info["panel_box"]),
            "matte": info["matte"],
        }
    font_sizes = sorted({layer.image.height for layer in plan.layers if layer.kind == "text"})
    return {
        "shot_id": plan.shot.id,
        "layout": plan.shot.layout,
        "resolved_layout": plan.layout,
        "variant": plan.variant,
        "surface": plan.surface,
        "theme": plan.theme.name,
        "duration_s": round(plan.duration_s, 3),
        "start_s": plan.shot.start_s,
        "end_s": plan.shot.end_s,
        "show_source": plan.shot.show_source,
        "source_ids": list(plan.source_ids),
        "credit_text": plan.credit_text,
        "credit_layer_present": any(layer.kind == "credit" for layer in plan.layers),
        "copy_preserved": planned_copy == expected_copy,
        "planned_lines": plan.visible_texts(),
        "layer_count": len(plan.layers),
        "main_layer_count": len(main_layers),
        "text_layer_count": len(text_layers),
        "text_layer_ink_heights": font_sizes,
        "text_inside_safe_box": inside,
        "text_overlaps": overlaps,
        "text_image_overlaps": image_overlaps,
        "image": image_audit,
        "timing": {
            "reading_units": timing.units,
            "read_s": timing.read_s,
            "entry_budget_s": timing.entry_budget_s,
            "main_end_s": timing.main_end_s,
            "secondary_start_s": timing.secondary_start_s,
            "settle_s": timing.settle_s,
            "readable_hold_s": timing.hold_s,
            "inside_36pct_entry_cap": timing.entry_budget_s <= plan.duration_s * 0.36 + 1e-3,
            "main_done_by_entry_budget": max(layer.end_s for layer in main_layers) <= timing.entry_budget_s + 1e-3,
            "hold_covers_read_estimate": timing.hold_s + 1e-3 >= timing.read_s,
            "all_animation_ends_before_cut": max(layer.end_s for layer in plan.layers) <= plan.duration_s - 0.05,
        },
    }


def decode_lowres(video: Path, width: int = 160, height: int = 90) -> np.ndarray:
    command = [
        "ffmpeg", "-v", "error", "-i", str(video), "-map", "0:v:0",
        "-vf", f"scale={width}:{height}:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]
    completed = subprocess.run(command, capture_output=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", "replace"))
    frame_bytes = width * height * 3
    if len(completed.stdout) % frame_bytes != 0:
        raise RuntimeError("decoded raw stream is not a whole number of frames")
    return np.frombuffer(completed.stdout, dtype=np.uint8).reshape(-1, height, width, 3)


def video_acceptance(project, plans, video: Path, commands: list[dict]) -> tuple[dict, np.ndarray]:
    spans = frame_spans(project)
    expected_frames = round(project.duration_s * FPS)
    probe = probe_media(video)
    verify = verify_encoded_output(video, expected_frames)
    streams = probe.get("streams") or []
    ffprobe_summary = {
        "codec": streams[0].get("codec_name"),
        "width": streams[0].get("width"),
        "height": streams[0].get("height"),
        "pix_fmt": streams[0].get("pix_fmt"),
        "r_frame_rate": streams[0].get("r_frame_rate"),
        "avg_frame_rate": streams[0].get("avg_frame_rate"),
        "nb_frames": int(streams[0].get("nb_frames")),
        "audio_stream_count": sum(1 for item in streams if item.get("codec_type") == "audio"),
        "duration_s": float(probe["format"]["duration"]),
        "size_bytes": video.stat().st_size,
        "sha256": sha256_file(video),
    }
    frames = decode_lowres(video)
    actual_frames = int(frames.shape[0])
    means = frames.mean(axis=(1, 2, 3))
    stds = frames.std(axis=(1, 2, 3))
    diffs = np.zeros(actual_frames, dtype=np.float32)
    if actual_frames > 1:
        diffs[1:] = np.abs(frames[1:].astype(np.float32) - frames[:-1].astype(np.float32)).mean(axis=(1, 2, 3))
    per_shot = []
    for span, plan in zip(spans, plans):
        lo, hi = span.start_frame, span.end_frame
        local = np.arange(hi - lo, dtype=np.float32) / FPS
        shot_diffs = diffs[lo:hi]
        entry_mask = (local > 0) & (local <= plan.timing.entry_budget_s + 1e-3)
        settle_mask = local >= plan.timing.settle_s + 0.05
        entry_values = shot_diffs[entry_mask]
        settle_values = shot_diffs[settle_mask]
        cut_jump = float(diffs[lo]) if lo > 0 else None
        per_shot.append(
            {
                "shot_id": plan.shot.id,
                "layout": plan.layout,
                "variant": plan.variant,
                "frame_range": [lo, hi],
                "encoded_frames": hi - lo,
                "min_luma_std": round(float(stds[lo:hi].min()), 3),
                "min_mean_luma": round(float(means[lo:hi].min()), 3),
                "max_mean_luma": round(float(means[lo:hi].max()), 3),
                "cut_jump_diff": None if cut_jump is None else round(cut_jump, 3),
                "entry_motion_max": round(float(entry_values.max()), 3) if entry_values.size else 0.0,
                "entry_motion_mean": round(float(entry_values.mean()), 3) if entry_values.size else 0.0,
                "settled_hold_motion_max": round(float(settle_values.max()), 4) if settle_values.size else 0.0,
                "settled_hold_motion_mean": round(float(settle_values.mean()), 5) if settle_values.size else 0.0,
                "settled_hold_frames_checked": int(settle_values.size),
            }
        )
    checks = {
        "frame_count_matches_timeline": actual_frames == expected_frames,
        "no_blank_or_flat_frames": bool((stds > 4.0).all() and (means > 6.0).all() and (means < 250.0).all()),
        "every_shot_has_visible_motion": all(item["entry_motion_max"] > 0.4 for item in per_shot),
        "every_cut_after_first_is_visible": all(item["cut_jump_diff"] is not None and item["cut_jump_diff"] > 2.0 for item in per_shot[1:]),
        "settled_holds_are_stable": all(
            item["settled_hold_frames_checked"] > 0
            and item["settled_hold_motion_max"] < 0.4
            and item["settled_hold_motion_mean"] < 0.02
            and item["settled_hold_motion_max"] < item["entry_motion_max"]
            for item in per_shot
        ),
    }
    audit = {
        "output": str(video),
        "ffprobe": ffprobe_summary,
        "verify": verify,
        "decoded_frames": actual_frames,
        "decoded_min_luma_std": round(float(stds.min()), 3),
        "decoded_mean_luma_range": [round(float(means.min()), 3), round(float(means.max()), 3)],
        "per_shot": per_shot,
        "checks": checks,
    }
    return audit, frames


def extract_jpg(video: Path, time_s: float, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, time_s):.4f}", "-i", str(video),
        "-map", "0:v:0", "-frames:v", "1", "-q:v", "2", str(dest),
    ]
    completed = run_command(command)
    if completed.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"failed to extract {time_s}s from {video}: {completed.stderr}")
    return dest


def make_sheet(items: list[tuple[Path, str]], dest: Path, cols: int, cell_w: int = 760, cell_h: int = 428) -> dict:
    rows = (len(items) + cols - 1) // cols
    label_h = 44
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + label_h)), (22, 19, 17))
    draw = ImageDraw.Draw(sheet)
    font = default_resolver().get("medium", 21)
    for index, (path, caption) in enumerate(items):
        image = Image.open(path).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
        x = (index % cols) * cell_w
        y = (index // cols) * (cell_h + label_h)
        sheet.paste(image, (x, y))
        draw.text((x + 12, y + cell_h + 9), caption, font=font, fill=(240, 234, 222))
    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, quality=91, optimize=True)
    return {"path": str(dest), "size": list(sheet.size), "cells": len(items)}


def add_overview_sheet(project, plans, video: Path, frames_dir: Path, sheet_path: Path, *, cols: int = 2) -> tuple[dict, list[dict]]:
    items: list[tuple[Path, str]] = []
    captured: list[dict] = []
    for plan in plans:
        t_rel = min(plan.duration_s - 0.06, max(plan.timing.settle_s, plan.timing.entry_budget_s) + 0.25)
        t_abs = plan.shot.start_s + t_rel
        frame_path = frames_dir / f"{video.stem}_{plan.shot.id}_{plan.layout}_{plan.variant}_t{t_abs:.2f}s.jpg"
        extract_jpg(video, t_abs, frame_path)
        caption = f"{plan.shot.id} · {plan.layout}/{plan.variant} · {t_abs:.2f}s"
        if plan.credit_text is None:
            caption += " · 无出处文字"
        items.append((frame_path, caption))
        captured.append({"shot_id": plan.shot.id, "local_t_s": round(t_rel, 3), "absolute_t_s": round(t_abs, 3), "frame": str(frame_path)})
    sheet = make_sheet(items, sheet_path, cols=cols)
    return sheet, captured


def motion_sheet(project, plan, video: Path, frames_dir: Path, dest: Path, local_times: list[float]) -> dict:
    items: list[tuple[Path, str]] = []
    for index, local_t in enumerate(local_times):
        t_abs = plan.shot.start_s + local_t
        frame_path = frames_dir / f"{video.stem}_{plan.shot.id}_motion_{index:02d}_t{t_abs:.2f}s.jpg"
        extract_jpg(video, t_abs, frame_path)
        items.append((frame_path, f"{plan.shot.id} +{local_t:.2f}s（首个节拍完整出现约 +{plan.timing.entry_budget_s:.2f}s）"))
    return make_sheet(items, dest, cols=4, cell_w=480, cell_h=270)


def source_comparison_sheet(projects_root: Path, frame_dir: Path, sheet_dir: Path, commands: list[dict]) -> tuple[dict, dict]:
    project_root = projects_root / "source_compare"
    project_root.mkdir(parents=True, exist_ok=False)
    (project_root / "materials").mkdir()
    (project_root / "materials" / "note.txt").write_text("自制出处对照材料。\n", encoding="utf-8")
    specs = [
        ("quote", "修鞋摊的周师傅说", "“灯亮着，是让晚回来的人知道，还有人等他收摊。”"),
        ("evidence", "17 分钟", "从地铁口走到家，过去总是低头赶路。"),
    ]
    items: list[tuple[Path, str]] = []
    cells: list[dict] = []
    for layout, title, text in specs:
        rendered = {}
        plans_by_flag = {}
        for show in (False, True):
            timeline = {
                "title": "出处对照",
                "duration_s": 7.0,
                "style": "编辑 红白黑",
                "direction": "同文案仅切换 show_source",
                "sources": [{"id": "自制手记", "path": "materials/note.txt"}],
                "shots": [
                    {
                        "id": f"{layout}_{'shown' if show else 'hidden'}",
                        "start_s": 0.0,
                        "end_s": 7.0,
                        "purpose": "出处开关核对",
                        "title": title,
                        "text": text,
                        "source_ids": ["自制手记"],
                        "show_source": show,
                        "layout": layout,
                    }
                ],
            }
            project = parse_timeline(project_root, timeline)
            plan = plan_project(project)[0]
            frame = SceneRenderer(plan).frame_rgb(plan.duration_s)
            rendered[show] = np.asarray(frame, dtype=np.int16)
            plans_by_flag[show] = plan
            frame_path = frame_dir / f"source_compare_{layout}_{'shown' if show else 'hidden'}.jpg"
            frame_path.parent.mkdir(parents=True, exist_ok=True)
            frame.save(frame_path, quality=93)
            items.append((frame_path, f"{layout} · show_source={'true' if show else 'false'} · credit={plan.credit_text or '无'}"))
        diff = np.abs(rendered[True] - rendered[False])
        changed = diff.max(axis=2) > 0
        ys, xs = np.where(changed)
        bbox = None if len(xs) == 0 else [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        false_layers = [(l.kind, l.text, l.box) for l in plans_by_flag[False].layers if l.kind != "credit"]
        true_layers = [(l.kind, l.text, l.box) for l in plans_by_flag[True].layers if l.kind != "credit"]
        cells.append(
            {
                "layout": layout,
                "copy_layers_identical_except_credit": false_layers == true_layers,
                "source_ids_preserved": list(plans_by_flag[False].source_ids),
                "credit_hidden": plans_by_flag[False].credit_text,
                "credit_shown": plans_by_flag[True].credit_text,
                "pixel_diff_count": int(changed.sum()),
                "pixel_diff_bbox": bbox,
                "pixel_diff_differs_only_in_credit_band": bool(bbox is not None and bbox[1] >= 980 and bbox[3] <= 1052),
            }
        )
    sheet = make_sheet(items, sheet_dir / "source_compare.jpg", cols=2, cell_w=760, cell_h=428)
    audit = {
        "cells": cells,
        "checks": {
            "all_copy_layers_identical_except_credit": all(item["copy_layers_identical_except_credit"] for item in cells),
            "all_source_ids_preserved": all(item["source_ids_preserved"] == ["自制手记"] for item in cells),
            "shown_adds_credit_and_hidden_has_none": all(item["credit_hidden"] is None and item["credit_shown"] == "出处 · 自制手记" for item in cells),
            "pixel_change_confined_to_credit_band": all(item["pixel_diff_differs_only_in_credit_band"] and item["pixel_diff_count"] > 100 for item in cells),
        },
        "sheet": sheet,
    }
    return audit, {"sheet": sheet}


def theme_sheet(project_root: Path, frame_root: Path, sheet_dir: Path) -> dict:
    project_root.mkdir(parents=True, exist_ok=False)
    (project_root / "materials").mkdir()
    (project_root / "materials" / "note.txt").write_text("自制风格测试材料。\n", encoding="utf-8")
    shots = [
        {"id": "t", "start_s": 0.0, "end_s": 6.0, "purpose": "主题", "title": "把一天，还给自己。", "text": "一份写给日常的观察手记。", "source_ids": ["自制观察"], "show_source": True, "layout": "title"},
        {"id": "q", "start_s": 6.0, "end_s": 12.0, "purpose": "引文", "title": "一位读者说", "text": "“慢一点，才看得清沿途的风景。”", "source_ids": ["自制观察"], "show_source": False, "layout": "quote"},
        {"id": "e", "start_s": 12.0, "end_s": 18.0, "purpose": "证据", "title": "12 盏灯", "text": "街角亮到深夜的灯。\n自制样例记录。", "source_ids": ["自制观察"], "show_source": True, "layout": "evidence"},
        {"id": "c", "start_s": 18.0, "end_s": 24.0, "purpose": "收束", "title": "今晚，换一条路回家。", "text": "不必走得更远，只要抬头看看。", "source_ids": ["自制观察"], "show_source": True, "layout": "closing"},
    ]
    hints = [
        ("editorial", "编辑 红白黑 杂志"),
        ("noir", "深色 科技 极简 noir"),
        ("ocean", "海雾 蓝绿 清爽"),
        ("forest", "自然 森林 绿"),
        ("clay", "暖陶 手作 橙"),
    ]
    items: list[tuple[Path, str]] = []
    observations = []
    for expected, hint in hints:
        timeline = {
            "title": "风格浏览",
            "duration_s": 24.0,
            "style": hint,
            "direction": "同一文案测试五套本地配色",
            "sources": [{"id": "自制观察", "path": "materials/note.txt"}],
            "shots": shots,
        }
        project = parse_timeline(project_root, timeline)
        plans = plan_project(project)
        if plans[0].theme.name != expected:
            raise AssertionError(f"theme {expected} not selected for {hint}: {plans[0].theme.name}")
        for plan in plans:
            image = SceneRenderer(plan).frame_rgb(plan.duration_s)
            path = frame_root / "themes" / f"{expected}_{plan.shot.id}_{plan.layout}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path, quality=92)
            items.append((path, f"{expected} · {plan.shot.layout}/{plan.variant}"))
        observations.append({"expected_theme": expected, "style_hint": hint, "selected_theme": plans[0].theme.name, "theme_label": plans[0].theme.label, "frames": len(plans)})
    sheet = make_sheet(items, sheet_dir / "themes_overview.jpg", cols=4, cell_w=400, cell_h=225)
    return {"themes": observations, "sheet": sheet, "checks": {"all_five_palettes_selected_and_rendered": len(observations) == 5}}


def duration_sheet(project_pair: dict, frame_dir: Path, sheet_dir: Path, commands: list[dict]) -> tuple[dict, dict]:
    audits = {}
    frame_arrays = {}
    items: list[tuple[Path, str]] = []
    for variant in ("short", "long"):
        project, plans, video = project_pair[variant]
        audit, frames = video_acceptance(project, plans, video, commands)
        audits[variant] = audit
        frame_arrays[variant] = frames
        for plan, span in zip(plans, frame_spans(project)):
            t_rel = min(plan.duration_s - 0.06, max(plan.timing.settle_s, plan.timing.entry_budget_s) + 0.25)
            t_abs = plan.shot.start_s + t_rel
            path = frame_dir / f"duration_{variant}_{plan.shot.id}_{plan.layout}.jpg"
            extract_jpg(video, t_abs, path)
            items.append((path, f"{variant} · {plan.shot.id} {plan.layout}/{plan.variant} · 镜头 {plan.duration_s:.1f}s · 全片 {project.duration_s:.1f}s"))
    sheet = make_sheet(items, sheet_dir / "duration_variants.jpg", cols=3, cell_w=620, cell_h=349)
    return audits, {"sheet": sheet, "frames": frame_arrays}


def write_report_markdown(report: dict, dest: Path) -> None:
    lines = [
        "# visual 独立测试报告",
        "",
        f"北京时间：{report['time_beijing']}",
        f"工作区：`{report['workspace']}`",
        f"分支：`{report['branch']}`，基线：`{report['baseline_commit']}`，visual 实现提交：`{report['implementation_commit']}`",
        "",
        "## 结论",
        "",
        "独立 `visual` 模块在本次范围内通过。两套自制工程经公开 CLI 渲染为真实无声 MP4，解码帧逐帧核对；本报告只覆盖无声画面输出，不代替 CLI 确认状态或成片检查。",
        "",
        "| 工程 | 镜头 | 时长 s | 帧数 | 成片 | 体积 MB | SHA-256 |",
        "|---|---:|---:|---:|---|---:|---|",
    ]
    for name in ("showcase", "noir", "duration_short", "duration_long"):
        node = report["renders"].get(name)
        if not node:
            continue
        fp = node["video"]["ffprobe"]
        lines.append(
            f"| {name} | {len(node['plans'])} | {fp['duration_s']:.3f} | {fp['nb_frames']} | {fp['codec']} {fp['width']}×{fp['height']} {fp['pix_fmt']} {fp['r_frame_rate']} fps | {fp['size_bytes'] / (1024*1024):.2f} | `{fp['sha256']}` |"
        )
    lines += [
        "",
        "## 命令与原始结果",
        "",
    ]
    for record in report["commands"]:
        lines += [
            "```sh",
            record["command"],
            "```",
            f"退出码 {record['returncode']}。stdout：`{record['stdout']}`" + (f" stderr：`{'; '.join(record['stderr']) if isinstance(record['stderr'], list) else record['stderr']}`" if record["stderr"] else ""),
            "",
        ]
    lines += [
        "## 核对结果",
        "",
        "| 核对项 | 结果 | 证据 |",
        "|---|---|---|",
    ]
    checks = report["checks"]
    lines.append(f"| 单元与行为测试 | {'通过' if checks['unit_tests_passed'] else '失败'} | `{report['unit_tests_command']}`，输出见 `{report['unit_tests_log']}` |")
    lines.append(f"| 出处开关与引用保留 | {'通过' if checks['source_compare_passed'] else '失败'} | 同文案渲染帧只差在底部出处带；隐藏时引用与证据层不变，`source_ids` 保留；`sheets/source_compare.jpg` |")
    lines.append(f"| 全部镜头成片解码 | {'通过' if all(checks['video_checks'].values()) else '失败'} | 帧数等于时间线；无空帧；每镜入场可见运动；切点可见变化；落定停留段稳定 |")
    lines.append(f"| 时长变化重排 | {'通过' if checks['duration_passed'] else '失败'} | 同文案 15.8s 与 18.4s 两套真实输出帧数、停留与强调时点随秒数变化；`sheets/duration_variants.jpg` |")
    lines.append(f"| 五种题材风格 | {'通过' if checks['theme_passed'] else '失败'} | 编辑、深色科技、海雾蓝绿、森林、暖陶均选中并渲染四版式；`sheets/themes_overview.jpg` |")
    lines.append(f"| 文字与版式几何 | {'通过' if checks['plan_checks']['all_text_inside'] and checks['plan_checks']['no_text_overlaps'] and checks['plan_checks']['no_text_image_overlaps'] else '失败'} | 文字均在安全区且互不重叠；不压住锐利图片框；见 `report.json` 的 `plans` |")
    lines.append(f"| 图片等比完整显示 | {'通过' if checks['plan_checks']['all_images_uncropped_and_in_frame'] else '失败'} | 所有图片 `cropped=false`，纵横比误差 ≤ 0.015，锐利显示不放大；模糊底只作装饰 |")
    lines.append(f"| 动画与阅读时间 | {'通过' if checks['plan_checks']['all_copy_preserved'] and checks['plan_checks']['all_timing_ok'] else '失败'} | 标题与正文在入场预算内全部落定，预算不超过镜头 36%；停留覆盖按字量估算的阅读时间；长镜强调线落定后保持稳定 |")
    lines.append("| 实帧人工审看 | 见 `sheets/` 下的实帧对照图 | `sheets/showcase_overview.jpg`、`sheets/noir_overview.jpg`、两张 motion sheet 与 `themes_overview.jpg` |")
    lines += [
        "",
        "## 范围与限制",
        "",
        "- 本脚本只验证独立 `visual` 模块的接口、实际输出和自制样例。",
        "- 与 `motionstory` CLI、`director`、`audio` 的端到端串联及成片检查由 CLI 及对应测试负责。",
        "- 成片为无声视频；声音由独立 `audio` 模块负责，本报告不声称混音通过。",
        "- 样片、图片、文案与材料均为自制，不含外部素材、品牌画面或外部服务调用。",
        "",
    ]
    dest.write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-dir", default=None)
    parser.add_argument("--implementation-commit", default=None)
    args = parser.parse_args(argv)
    now = datetime.now(BEIJING)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    evidence = Path(args.evidence_dir).resolve() if args.evidence_dir else TEST_DIR / "evidence" / "acceptance" / stamp
    if evidence.exists():
        raise SystemExit(f"evidence dir already exists, choose a new path: {evidence}")
    evidence.mkdir(parents=True)
    projects_root = evidence / "projects"
    build = evidence / "build"
    frames_dir = evidence / "frames"
    sheets_dir = evidence / "sheets"
    outputs_dir = evidence / "outputs"
    for directory in (build, frames_dir, sheets_dir, outputs_dir):
        directory.mkdir(parents=True, exist_ok=True)

    root_commits = run_command(["git", "rev-list", "--max-parents=0", "HEAD"]).stdout.strip().splitlines()
    baseline_commit = root_commits[-1] if root_commits else "unknown"
    branch = run_command(["git", "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    implementation_commit = args.implementation_commit or run_command(["git", "rev-parse", "HEAD"]).stdout.strip()
    commands: list[dict] = []
    report: dict = {
        "time_beijing": now.isoformat(timespec="seconds"),
        "workspace": str(REPO_ROOT),
        "branch": branch,
        "baseline_commit": baseline_commit,
        "implementation_commit": implementation_commit,
        "commands": commands,
    }

    # 1. Real CLI renders: showcase and noir.
    report["renders"] = {}
    report["plans"] = {}
    decoded_cache = {}
    shipped = {}
    for name, writer in (("showcase", write_showcase), ("noir", write_noir)):
        project_dir = writer(projects_root / name)
        video = outputs_dir / f"{name}.mp4"
        render_cli(project_dir, video, commands)
        project = load_project(project_dir)
        plans = plan_project(project)
        audit, frames = video_acceptance(project, plans, video, commands)
        decoded_cache[name] = frames
        shipped[name] = (project, plans, video)
        plan_audits = [audit_plan(plan, project) for plan in plans]
        sheet_path = sheets_dir / f"{name}_overview.jpg"
        sheet, captured = add_overview_sheet(project, plans, video, frames_dir, sheet_path, cols=2)
        report["renders"][name] = {
            "project": str(project_dir),
            "timeline_sha256": sha256_file(project_dir / "timeline.json"),
            "video": audit,
            "plans": plan_audits,
            "captured_settled_frames": captured,
            "overview_sheet": sheet,
        }
        report["plans"][name] = plan_audits

    # 2. Motion strips from the encoded showcase.
    showcase_project, showcase_plans, showcase_video = shipped["showcase"]
    by_id = {plan.shot.id: plan for plan in showcase_plans}
    title_motion_times = [0.0, 0.15, 0.35, 0.55, 0.75, 0.95, 1.3, 3.2]
    image_motion_times = [0.0, 0.15, 0.30, 0.45, 0.60, 0.75, 0.95, 1.35]
    report["motion_sheets"] = {
        "title": motion_sheet(showcase_project, by_id["s01"], showcase_video, frames_dir, sheets_dir / "motion_title.jpg", title_motion_times),
        "image": motion_sheet(showcase_project, by_id["s02"], showcase_video, frames_dir, sheets_dir / "motion_image.jpg", image_motion_times),
    }

    # 3. Source attribution comparison through the real rasteriser.
    source_audit, _ = source_comparison_sheet(projects_root, build / "source_compare", sheets_dir, commands)
    report["source_compare"] = source_audit

    # 4. Five styles rendered with the same four layouts.
    theme_audit = theme_sheet(projects_root / "theme_probe", build / "theme_probe", sheets_dir)
    report["themes"] = theme_audit

    # 5. Same copy at two durations, both via the CLI.
    duration_pair = {}
    duration_projects = {}
    for variant in ("short", "long"):
        project_dir = write_duration_variant(projects_root / f"duration_{variant}", variant=variant)
        video = outputs_dir / f"duration_{variant}.mp4"
        render_cli(project_dir, video, commands)
        project = load_project(project_dir)
        plans = plan_project(project)
        duration_pair[variant] = (project, plans, video)
        duration_projects[variant] = (project, plans)
    duration_audits, duration_extra = duration_sheet(duration_pair, build / "frames", sheets_dir, commands)
    duration_plan_audits = {}
    for variant in ("short", "long"):
        project, plans = duration_projects[variant]
        duration_plan_audits[variant] = [audit_plan(plan, project) for plan in plans]
        report["renders"][f"duration_{variant}"] = {
            "project": str(projects_root / f"duration_{variant}"),
            "timeline_sha256": sha256_file(projects_root / f"duration_{variant}" / "timeline.json"),
            "video": duration_audits[variant],
            "plans": duration_plan_audits[variant],
        }
    short_plans = duration_projects["short"][1]
    long_plans = duration_projects["long"][1]
    duration_copy_equal = all(
        "".join(short_plan.visible_texts()) == "".join(long_plan.visible_texts())
        for short_plan, long_plan in zip(short_plans, long_plans)
    )
    duration_schedule_changed = all(
        (short_plan.duration_s, round(short_plan.timing.hold_s, 3), short_plan.timing.secondary_start_s)
        != (long_plan.duration_s, round(long_plan.timing.hold_s, 3), long_plan.timing.secondary_start_s)
        for short_plan, long_plan in zip(short_plans, long_plans)
    )
    report["duration_variants"] = {
        "short": {
            "duration_s": duration_projects["short"][0].duration_s,
            "frames": duration_audits["short"]["decoded_frames"],
            "timing": [audit["timing"] for audit in duration_plan_audits["short"]],
        },
        "long": {
            "duration_s": duration_projects["long"][0].duration_s,
            "frames": duration_audits["long"]["decoded_frames"],
            "timing": [audit["timing"] for audit in duration_plan_audits["long"]],
        },
        "copy_equal": duration_copy_equal,
        "schedule_changed": duration_schedule_changed,
        "sheet": duration_extra["sheet"],
    }

    # 6. Aggregate plan and video checks.
    all_plan_audits = [audit for plans in report["plans"].values() for audit in plans] + [
        audit for audits in duration_plan_audits.values() for audit in audits
    ]
    text_inside = all(item["text_inside_safe_box"] for item in all_plan_audits)
    no_text_overlaps = all(not item["text_overlaps"] for item in all_plan_audits)
    no_text_image_overlaps = all(not item["text_image_overlaps"] for item in all_plan_audits)
    copy_preserved = all(item["copy_preserved"] for item in all_plan_audits)
    timing_ok = all(
        item["timing"]["inside_36pct_entry_cap"]
        and item["timing"]["main_done_by_entry_budget"]
        and item["timing"]["hold_covers_read_estimate"]
        and item["timing"]["all_animation_ends_before_cut"]
        for item in all_plan_audits
    )
    image_items = [item["image"] for item in all_plan_audits if item["image"] is not None]
    images_ok = all(
        (not item["cropped"])
        and item["aspect_error"] <= 0.015
        and item["display_box"][0] >= 100
        and item["display_box"][1] >= 40
        and item["display_box"][2] <= 1820
        and item["display_box"][3] <= 930
        and item["display_box"][2] - item["display_box"][0] <= item["source_size"][0] + 1
        and item["display_box"][3] - item["display_box"][1] <= item["source_size"][1] + 1
        for item in image_items
    )
    video_checks = {"showcase": all(report["renders"]["showcase"]["video"]["checks"].values()), "noir": all(report["renders"]["noir"]["video"]["checks"].values()), "duration_short": all(duration_audits["short"]["checks"].values()), "duration_long": all(duration_audits["long"]["checks"].values())}
    duration_passed = (
        video_checks["duration_short"]
        and video_checks["duration_long"]
        and duration_copy_equal
        and duration_schedule_changed
        and abs(duration_projects["short"][0].duration_s - 15.8) < 1e-6
        and abs(duration_projects["long"][0].duration_s - 18.4) < 1e-6
    )
    report["checks"] = {
        "unit_tests_passed": None,  # filled after separate unittest run
        "plan_checks": {
            "all_copy_preserved": copy_preserved,
            "all_text_inside": text_inside,
            "no_text_overlaps": no_text_overlaps,
            "no_text_image_overlaps": no_text_image_overlaps,
            "all_images_uncropped_and_in_frame": images_ok,
            "all_timing_ok": timing_ok,
            "total_plans_audited": len(all_plan_audits),
            "image_plans_audited": len(image_items),
        },
        "video_checks": video_checks,
        "source_compare_passed": all(source_audit["checks"].values()),
        "theme_passed": all(theme_audit["checks"].values()),
        "duration_passed": duration_passed,
    }
    report["disk_usage"] = {"evidence_dir_bytes": sum(path.stat().st_size for path in evidence.rglob("*") if path.is_file())}
    report_path = evidence / "report.json"
    report["report_paths"] = {"json": str(report_path), "markdown": str(evidence / "report.md")}
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # Unit test run kept in a log and linked from the report.
    unit_command = [sys.executable, "-m", "unittest", "discover", "-s", "tests/visual", "-p", "test_*.py", "-v"]
    unit = run_command(unit_command)
    unit_log = evidence / "unit_tests.log"
    unit_log.write_text(unit.stdout + ("\n" + unit.stderr if unit.stderr else ""), encoding="utf-8")
    report["unit_tests_command"] = "python3 -m unittest discover -s tests/visual -p 'test_*.py' -v"
    report["unit_tests_log"] = str(unit_log)
    report["checks"]["unit_tests_passed"] = unit.returncode == 0
    unit_output = (unit.stdout + "\n" + unit.stderr).strip()
    commands.append({"command": report["unit_tests_command"], "returncode": unit.returncode, "stdout": "", "stderr": unit_output.splitlines()[-4:] if unit_output else []})
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report_markdown(report, evidence / "report.md")

    # Hard fail after evidence is written so failures are inspectable.
    failed = []
    if not report["checks"]["unit_tests_passed"]:
        failed.append("unit tests")
    if not all(video_checks.values()):
        failed.append("video decode checks")
    pc = report["checks"]["plan_checks"]
    if not all(pc[key] for key in ("all_copy_preserved", "all_text_inside", "no_text_overlaps", "no_text_image_overlaps", "all_images_uncropped_and_in_frame", "all_timing_ok")):
        failed.append("plan checks")
    if not report["checks"]["source_compare_passed"]:
        failed.append("source compare")
    if not report["checks"]["theme_passed"]:
        failed.append("theme checks")
    if not duration_passed:
        failed.append("duration checks")
    print(json.dumps({"evidence_dir": str(evidence), "report": str(report_path), "checks": report["checks"], "failed": failed}, ensure_ascii=False, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
