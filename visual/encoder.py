"""Silent H.264 MP4 encoding, output verification, and no-overwrite publish."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from .errors import VisualError
from .renderer import prepare_project
from .timeline import FPS, HEIGHT, WIDTH, load_project


def _which(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise VisualError(f"未找到 {name}：请先在本机安装 FFmpeg，并确保 {name} 在 PATH 中可用。")
    return found


def probe_media(path: Path) -> dict[str, Any]:
    ffprobe = _which("ffprobe")
    command = [
        ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)
    ]
    completed = subprocess.run(command, text=True, capture_output=True, check=False)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[-1200:]
        raise VisualError(f"ffprobe 无法读取成片 {path}：{detail or '未知错误'}")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise VisualError(f"ffprobe 输出不是有效 JSON：{exc}") from exc


def _frame_rate(value: str | None) -> float | None:
    if not value or value == "0/0":
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            return float(num) / float(den) if float(den) else None
        return float(value)
    except ValueError:
        return None


def verify_encoded_output(path: Path, expected_frames: int) -> dict[str, Any]:
    probe = probe_media(path)
    streams = probe.get("streams") or []
    videos = [item for item in streams if item.get("codec_type") == "video"]
    audios = [item for item in streams if item.get("codec_type") == "audio"]
    problems: list[str] = []
    if len(videos) != 1:
        problems.append(f"应只有 1 条视频流，实际 {len(videos)} 条")
    if audios:
        problems.append(f"visual 输出必须无声，实际发现 {len(audios)} 条音频流")
    if videos:
        video = videos[0]
        if video.get("codec_name") != "h264":
            problems.append(f"视频编码应为 h264，实际 {video.get('codec_name')}")
        if video.get("width") != WIDTH or video.get("height") != HEIGHT:
            problems.append(f"分辨率应为 {WIDTH}x{HEIGHT}，实际 {video.get('width')}x{video.get('height')}")
        if video.get("pix_fmt") != "yuv420p":
            problems.append(f"像素格式应为 yuv420p，实际 {video.get('pix_fmt')}")
        rate = _frame_rate(video.get("avg_frame_rate")) or _frame_rate(video.get("r_frame_rate"))
        if rate is None or abs(rate - FPS) > 0.01:
            problems.append(f"帧率应为 {FPS} fps，实际 {video.get('avg_frame_rate') or video.get('r_frame_rate')}")
        if video.get("nb_frames") not in (None, "N/A"):
            try:
                if int(video["nb_frames"]) != expected_frames:
                    problems.append(f"帧数应为 {expected_frames}，实际 {video['nb_frames']}")
            except ValueError:
                problems.append(f"无法解析帧数 {video.get('nb_frames')!r}")
    else:
        video = {}
    try:
        duration = float((probe.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
        problems.append("无法从成片读取时长")
    expected_duration = expected_frames / FPS
    if duration is not None and abs(duration - expected_duration) > 0.08:
        problems.append(f"成片时长 {duration:.3f}s 与预期 {expected_duration:.3f}s 相差过大")
    if problems:
        raise VisualError("成片自检失败：" + "；".join(problems))
    return {
        "duration_s": round(duration or expected_duration, 3),
        "frames": expected_frames,
        "width": WIDTH,
        "height": HEIGHT,
        "fps": FPS,
        "video_codec": video.get("codec_name", "h264"),
        "pix_fmt": video.get("pix_fmt", "yuv420p"),
        "audio_streams": 0,
        "size_bytes": path.stat().st_size,
    }


def render_project_video(project_argument: str | os.PathLike[str], output_argument: str | os.PathLike[str]) -> dict[str, Any]:
    project = load_project(project_argument)
    output = Path(output_argument).expanduser()
    if output.exists():
        raise VisualError(f"输出文件已存在，拒绝覆盖：{output}（请换新路径，既有输出会保留）")
    if output.parent.exists() and not output.parent.is_dir():
        raise VisualError(f"输出目录无效：{output.parent} 不是目录")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise VisualError(f"无法创建输出目录 {output.parent}：{exc}") from exc
    ffmpeg = _which("ffmpeg")
    _which("ffprobe")

    prepared = prepare_project(project)
    expected_frames = prepared.total_frames
    temp = output.parent / f".{output.stem}.visual-partial-{uuid.uuid4().hex}.mp4"
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-framerate",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(FPS),
        "-g",
        "60",
        "-color_range",
        "tv",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        "-metadata",
        f"title={project.title}",
        "-f",
        "mp4",
        str(temp),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    written = 0
    pipe_broken = False
    try:
        assert process.stdin is not None
        for span in prepared.spans:
            renderer = prepared.renderers[span.shot_index]
            for local_frame in range(span.frame_count):
                local_t = local_frame / FPS
                frame = renderer.frame_bytes(local_t)
                if len(frame) != WIDTH * HEIGHT * 3:
                    raise VisualError(f"内部帧尺寸错误：{len(frame)} 字节")
                try:
                    process.stdin.write(frame)
                except BrokenPipeError:
                    pipe_broken = True
                    break
                written += 1
            if pipe_broken:
                break
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        stderr = (process.stderr.read() if process.stderr is not None else b"").decode("utf-8", "replace")
        return_code = process.wait()
        if return_code != 0 or written != expected_frames:
            detail = stderr.strip()[-1800:] if stderr.strip() else "FFmpeg 没有给出错误信息"
            raise VisualError(f"FFmpeg 编码失败（退出码 {return_code}，写入 {written}/{expected_frames} 帧）：{detail}")
        check = verify_encoded_output(temp, expected_frames)
        if output.exists():
            raise VisualError(f"输出文件已存在，拒绝覆盖：{output}")
        try:
            os.link(temp, output)
        except FileExistsError as exc:
            raise VisualError(f"输出文件已存在，拒绝覆盖：{output}") from exc
        except OSError:
            # Filesystems without hard links: keep the exclusive existence check.
            if output.exists():
                raise VisualError(f"输出文件已存在，拒绝覆盖：{output}")
            os.replace(temp, output)
        if temp.exists():
            temp.unlink(missing_ok=True)
    except Exception:
        try:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
        except Exception:
            pass
        try:
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
        except Exception:
            pass
        temp.unlink(missing_ok=True)
        raise
    return {
        "output": str(output),
        "title": project.title,
        "theme": prepared.plans[0].theme.name if prepared.plans else None,
        "shots": len(prepared.spans),
        **check,
    }
