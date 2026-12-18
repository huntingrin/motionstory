"""External module calls, media probing, FFmpeg composition, and publishing."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

from . import store
from .errors import MotionstoryError

# Sibling modules (director, visual, audio) live next to the motionstory package.
MODULE_ROOT = Path(__file__).resolve().parent.parent

# Frame rounding and AAC priming can shift container duration by a few tens of ms.
COMPOSE_DURATION_TOLERANCE_S = 0.15


def module_available(module: str) -> bool:
    root = MODULE_ROOT
    return (root / module / "__main__.py").is_file() or (root / f"{module}.py").is_file()


def ensure_module_available(module: str, purpose: str) -> None:
    if module_available(module):
        return
    raise MotionstoryError(
        f"{module} 模块未就绪：在 {MODULE_ROOT} 下未找到可运行的 {module} 模块。"
        f"{purpose}需要在 {module} 合入后执行；brief、status、confirm 仍可独立使用。"
    )


def run_project_module(module: str, project: Path, output: Path, label: str) -> None:
    ensure_module_available(module, label)
    env = os.environ.copy()
    root = str(MODULE_ROOT)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = root if not existing else root + os.pathsep + existing
    command = [sys.executable, "-m", module, str(project), str(output)]
    try:
        completed = subprocess.run(
            command, cwd=root, env=env, text=True, capture_output=True, check=False
        )
    except OSError as exc:
        raise MotionstoryError(f"{module} 模块无法启动：{exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        if len(detail) > 2000:
            detail = detail[-2000:]
        raise MotionstoryError(
            f"{module} 模块执行失败（退出码 {completed.returncode}，{label}）：{detail or '没有错误输出'}"
        )
    if not output.is_file():
        raise MotionstoryError(f"{module} 模块退出码为 0，但没有生成{label}输出文件：{output}")
    if output.stat().st_size == 0:
        raise MotionstoryError(f"{module} 模块生成的{label}输出文件为空：{output}")


def ensure_executable(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise MotionstoryError(f"未找到 {name}：请先在本机安装并在 PATH 中可用。")
    return found


def probe_media(path: Path) -> dict[str, Any]:
    ffprobe = ensure_executable("ffprobe")
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        completed = subprocess.run(command, text=True, capture_output=True, check=False)
    except OSError as exc:
        raise MotionstoryError(f"ffprobe 无法启动：{exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-1000:]
        raise MotionstoryError(f"ffprobe 无法读取媒体 {path.name}：{detail or '未知错误'}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise MotionstoryError(f"ffprobe 输出不是有效 JSON：{exc}") from exc


def probe_duration_s(probe: dict[str, Any]) -> float | None:
    container = probe.get("format") or {}
    candidates: list[float] = []
    try:
        value = float(container.get("duration"))
        if math.isfinite(value) and value > 0:
            return value
    except (TypeError, ValueError):
        pass
    for stream in probe.get("streams") or []:
        try:
            value = float(stream.get("duration"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            candidates.append(value)
    return max(candidates) if candidates else None


def _has_stream(probe: dict[str, Any], kind: str) -> bool:
    return any(stream.get("codec_type") == kind for stream in probe.get("streams") or [])


def summarize_probe(probe: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {"duration_s": probe_duration_s(probe)}
    for kind in ("video", "audio"):
        stream = next(
            (item for item in probe.get("streams") or [] if item.get("codec_type") == kind), None
        )
        if stream is None:
            continue
        if kind == "video":
            summary["video"] = {
                "codec": stream.get("codec_name"),
                "width": stream.get("width"),
                "height": stream.get("height"),
            }
        else:
            summary["audio"] = {
                "codec": stream.get("codec_name"),
                "sample_rate": stream.get("sample_rate"),
                "channels": stream.get("channels"),
            }
    return summary


def check_media_duration(duration: float | None, expected_s: float, label: str) -> None:
    if duration is None:
        raise MotionstoryError(f"{label} 无法读取时长；不能进入 FFmpeg 合成。")
    drift = abs(duration - expected_s)
    if drift > COMPOSE_DURATION_TOLERANCE_S:
        raise MotionstoryError(
            f"{label} 时长 {duration:.3f}s 与时间线 {expected_s:.3f}s 相差 {drift:.3f}s"
            f"（允许不超过 {COMPOSE_DURATION_TOLERANCE_S:.2f}s）；拒绝用错长度或旧片素材合成。"
        )


def validate_intermediate(probe: dict[str, Any], kind: str, expected_s: float, label: str) -> None:
    if not _has_stream(probe, kind):
        content = "视频流" if kind == "video" else "音频流"
        raise MotionstoryError(f"{label} 输出中没有{content}：与约定不符，不能合成。")
    check_media_duration(probe_duration_s(probe), expected_s, label)


def compose_mp4(video: Path, audio: Path, output: Path, expected_s: float) -> dict[str, Any]:
    ffmpeg = ensure_executable("ffmpeg")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-n",
        "-i",
        str(video),
        "-i",
        str(audio),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]
    try:
        completed = subprocess.run(command, text=True, capture_output=True, check=False)
    except OSError as exc:
        raise MotionstoryError(f"FFmpeg 无法启动：{exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-2000:]
        raise MotionstoryError(f"FFmpeg 合成失败（退出码 {completed.returncode}）：{detail or '没有错误输出'}")
    if not output.is_file() or output.stat().st_size == 0:
        raise MotionstoryError("FFmpeg 退出码为 0，但没有生成有效的 MP4 输出。")
    probe = probe_media(output)
    validate_intermediate(probe, "video", expected_s, "合成后的 MP4 ")
    validate_intermediate(probe, "audio", expected_s, "合成后的 MP4 ")
    return probe


def slugify(title: str, max_length: int = 48) -> str:
    normalized = unicodedata.normalize("NFKC", title)
    pieces: list[str] = []
    previous_dash = False
    for char in normalized:
        if char.isalnum() or char in "-_":
            pieces.append(char)
            previous_dash = char == "-"
        elif not previous_dash:
            pieces.append("-")
            previous_dash = True
    slug = "".join(pieces).strip("-_")[:max_length].rstrip("-_")
    return slug or "film"


def publish_output(project: Path, title: str, rendered: Path) -> tuple[str, Path]:
    directory = store.outputs_dir(project)
    if directory.exists() and not directory.is_dir():
        raise MotionstoryError(f"输出路径不是目录：{directory}；请先修正工程目录结构。")
    directory.mkdir(parents=True, exist_ok=True)
    slug = slugify(title)
    pattern = re.compile(r"^" + re.escape(slug) + r"-v(\d+)\.mp4$")
    highest = 0
    for entry in directory.iterdir():
        match = pattern.match(entry.name)
        if match:
            highest = max(highest, int(match.group(1)))
    number = highest + 1
    while True:
        final = directory / f"{slug}-v{number:02d}.mp4"
        if not final.exists():
            break
        number += 1
    os.replace(rendered, final)
    store._fsync_dir(directory)
    return final.relative_to(project).as_posix(), final
