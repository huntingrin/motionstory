"""Turn one timeline.json into one mixed WAV and a measured report."""
from __future__ import annotations

import hashlib
import math
import os
import uuid
from pathlib import Path

import numpy as np

from . import dsp
from .errors import AudioError
from .media import (
    CHANNELS,
    SAMPLE_RATE,
    VOICE_FILTER,
    decode_audio,
    read_wav_header,
    write_pcm16,
)
from .metrics import finite_or_none, measure_file, rms_db
from .timeline import SfxCue, TimelineSpec, VoiceCue, load_timeline

MIX_POLICY = {
    "sample_rate": SAMPLE_RATE,
    "channels": CHANNELS,
    "format": "pcm_s16le",
    "target_integrated_lufs": dsp.TARGET_LUFS,
    "true_peak_ceiling_dbtp": dsp.TRUE_PEAK_CEILING_DBTP,
    "limiter_ceiling_dbfs": dsp.LIMIT_CEILING_DBFS,
    "voice_target_lufs": dsp.VOICE_TARGET_LUFS,
    "voice_adjust_limit_db": dsp.VOICE_ADJUST_LIMIT_DB,
    "music_bed_lufs": dsp.MUSIC_BED_LUFS,
    "duck_depth_db": dsp.DUCK_DEPTH_DB,
    "duck_attack_s": dsp.DUCK_ATTACK_S,
    "duck_release_s": dsp.DUCK_RELEASE_S,
    "carve_band_hz": list(dsp.CARVE_BAND_HZ),
    "carve_depth": dsp.CARVE_DEPTH,
    "sfx_peak_dbfs": dsp.SFX_PEAK_DBFS,
    "sfx_duck_depth_db": dsp.SFX_DUCK_DEPTH_DB,
    "music_loop_max_crossfade_s": dsp.MUSIC_LOOP_MAX_CROSSFADE_S,
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _round(value: float | None, digits: int = 3) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(float(value), digits)


def _prepare_output(output_arg: str | Path, overwrite: bool) -> Path:
    output = Path(output_arg).expanduser()
    if output.exists():
        if output.is_dir():
            raise AudioError(f"输出路径是目录而不是 WAV 文件：{output}")
        if not overwrite:
            raise AudioError(
                f"输出文件已存在，未覆盖既有结果：{output}；请换一个新输出路径，或在明确需要覆盖时加 --force。"
            )
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AudioError(f"无法创建输出目录 {output.parent}：{exc}") from exc
    return output


def render_audio(
    project_arg: str | Path,
    output_arg: str | Path,
    *,
    overwrite: bool = False,
) -> dict:
    """Mix PROJECT/timeline.json into OUTPUT_WAV and return the evidence report."""
    project_root = Path(project_arg).expanduser()
    if not project_root.is_dir():
        raise AudioError(f"工程目录不存在：{project_root}")
    project_root = project_root.resolve()
    output = _prepare_output(output_arg, overwrite)
    spec: TimelineSpec = load_timeline(project_root)
    duration_s = spec.duration_s
    target_samples = int(round(duration_s * SAMPLE_RATE))
    if target_samples <= 0:
        raise AudioError(f"timeline.duration_s={duration_s} 太短，无法生成至少 1 个采样的 WAV。")
    sample_tolerance = max(2, int(round(0.002 * SAMPLE_RATE)))
    warnings: list[str] = []

    cache: dict[tuple[str, str], np.ndarray] = {}

    def load(resource_path: Path, label: str, kind: str) -> np.ndarray:
        key = (str(resource_path.resolve()), kind)
        if key not in cache:
            cache[key] = decode_audio(
                resource_path,
                label,
                audio_filter=VOICE_FILTER if kind == "voice" else None,
            )
        return cache[key]

    # Decode every referenced asset first and collect all window/overflow problems.
    voice_items: list[tuple[VoiceCue, np.ndarray]] = []
    sfx_items: list[tuple[SfxCue, np.ndarray]] = []
    overflow_issues: list[str] = []
    for cue in spec.voice_cues:
        clip = load(cue.resource.path, f"镜头 {cue.shot_id!r} 的人声", "voice")
        voice_items.append((cue, clip))
        start_sample = int(round(cue.start_s * SAMPLE_RATE))
        clip_duration = len(clip) / SAMPLE_RATE
        window = cue.shot_end_s - cue.start_s
        if clip_duration > window + 0.002 or start_sample + len(clip) > target_samples + sample_tolerance:
            overflow_issues.append(
                f"镜头 {cue.shot_id!r} 的人声 {cue.resource.rel_path!r} 长 {clip_duration:.3f}s，"
                f"但镜头窗口只有 {window:.3f}s（超出 {max(0.0, clip_duration - window):.3f}s）。"
                "不截断关键人声；请缩短录音、重排镜头或换用能完整容纳的文件。"
            )
    for cue in spec.sfx_cues:
        clip = load(cue.resource.path, f"镜头 {cue.shot_id!r} 的音效", "sfx")
        sfx_items.append((cue, clip))
        start_sample = int(round(cue.start_s * SAMPLE_RATE))
        end_s = (start_sample + len(clip)) / SAMPLE_RATE
        if start_sample + len(clip) > target_samples + sample_tolerance:
            overflow_issues.append(
                f"镜头 {cue.shot_id!r} 的音效 {cue.resource.rel_path!r} 从 {cue.start_s:.3f}s 起长 {len(clip) / SAMPLE_RATE:.3f}s，"
                f"结束于 {end_s:.3f}s，超出时间线总长 {duration_s:.3f}s（超出 {end_s - duration_s:.3f}s）。"
                "不截断关键音效；请缩短素材、调整入点或延长并重排时间线。"
            )
    if overflow_issues:
        raise AudioError("音频素材与镜头时间线不匹配，不能静默裁剪：\n - " + "\n - ".join(overflow_issues))

    # Music bed: normalise, extend by crossfaded looping or take the timeline head, fade both ends.
    music_bus: np.ndarray | None = None
    music_report: dict | None = None
    if spec.music is not None:
        raw_music = load(spec.music.path, "配乐 timeline.music", "music")
        try:
            music_norm, music_gain_db, raw_music_lufs = dsp.normalize_music(raw_music)
        except ValueError as exc:
            raise AudioError(f"timeline.music 是静音文件，无法作为配乐：{spec.music.rel_path}") from exc
        bed, loop_info = dsp.build_music_bed(music_norm, target_samples)
        bed_faded = dsp.apply_fades(bed, dsp.MUSIC_FADE_IN_S, dsp.MUSIC_FADE_OUT_S)
        music_bus = bed_faded
        music_report = {
            "path": spec.music.rel_path,
            "source_duration_s": round(len(raw_music) / SAMPLE_RATE, 4),
            "used_duration_s": round(target_samples / SAMPLE_RATE, 4),
            "source_lufs": _round(raw_music_lufs),
            "bed_target_lufs": dsp.MUSIC_BED_LUFS,
            "gain_db": _round(music_gain_db),
            "fade_in_s": round(min(dsp.MUSIC_FADE_IN_S, (target_samples // 4) / SAMPLE_RATE), 4),
            "fade_out_s": round(min(dsp.MUSIC_FADE_OUT_S, (target_samples // 4) / SAMPLE_RATE), 4),
            **loop_info,
        }
        if loop_info["looped"]:
            warnings.append(
                f"配乐素材仅 {len(raw_music) / SAMPLE_RATE:.3f}s，短于时间线 {duration_s:.3f}s；"
                f"已做 {loop_info['loop_count']} 次等功率交叉淡化循环扩展（交叉 {loop_info['crossfade_s']:.3f}s），未改动人声。"
            )
        elif loop_info["source_trimmed"]:
            warnings.append(
                f"配乐素材 {len(raw_music) / SAMPLE_RATE:.3f}s 长于时间线 {duration_s:.3f}s；"
                f"只取前 {duration_s:.3f}s 并在末尾 {music_report['fade_out_s']:.3f}s 淡出，未截断人声或音效。"
            )

    # Voice cues: each clip starts at its shot.start_s, normalized per clip, never cropped.
    voice_bus = np.zeros((target_samples, CHANNELS), dtype=np.float32)
    voice_rows: list[dict] = []
    placed_voice: list[tuple[dict, int, int]] = []
    speech_intervals: list[tuple[float, float]] = []
    for cue, clip in voice_items:
        processed, adjust_db, raw_lufs = dsp.normalize_voice_clip(clip)
        start = int(round(cue.start_s * SAMPLE_RATE))
        end = min(start + len(processed), target_samples)
        voice_bus[start:end] += processed[: end - start]
        clip_duration = len(processed) / SAMPLE_RATE
        peak = float(np.max(np.abs(processed))) if processed.size else 0.0
        row = {
            "shot_id": cue.shot_id,
            "path": cue.resource.rel_path,
            "start_s": round(cue.start_s, 6),
            "placed_sample": start,
            "clip_duration_s": round(clip_duration, 6),
            "end_s": round((start + len(processed)) / SAMPLE_RATE, 6),
            "shot_end_s": round(cue.shot_end_s, 6),
            "raw_lufs": _round(raw_lufs),
            "gain_db": _round(adjust_db),
            "peak_dbfs": _round(20.0 * math.log10(max(peak, 1e-9)), 2),
            "voice_over_music_rms_db": None,
        }
        if raw_lufs is not None and abs(dsp.VOICE_TARGET_LUFS - raw_lufs) > dsp.VOICE_ADJUST_LIMIT_DB + 0.01:
            warnings.append(
                f"镜头 {cue.shot_id!r} 人声原始响度 {raw_lufs:.2f} LUFS 与目标 {dsp.VOICE_TARGET_LUFS} LUFS 相差超过 "
                f"{dsp.VOICE_ADJUST_LIMIT_DB} dB 上限，按限幅增益 {adjust_db:+.2f} dB 处理；可考虑先检查录音电平。"
            )
        voice_rows.append(row)
        placed_voice.append((row, start, start + len(processed)))
        speech_intervals.append((cue.start_s, (start + len(processed)) / SAMPLE_RATE))

    # SFX cues: each clip starts at its shot.start_s, peak-normalised, natural tail allowed across shots.
    sfx_bus = np.zeros((target_samples, CHANNELS), dtype=np.float32)
    sfx_rows: list[dict] = []
    placed_sfx: list[tuple[dict, int, int]] = []
    for cue, clip in sfx_items:
        try:
            processed, gain_db = dsp.normalize_sfx_clip(clip)
        except ValueError as exc:
            raise AudioError(f"镜头 {cue.shot_id!r} 的音效是静音文件：{cue.resource.rel_path}") from exc
        start = int(round(cue.start_s * SAMPLE_RATE))
        natural_end = start + len(processed)
        kept_end = min(natural_end, target_samples)
        sfx_bus[start:kept_end] += processed[: kept_end - start]
        tail_clipped = max(0, natural_end - target_samples)
        row = {
            "shot_id": cue.shot_id,
            "path": cue.resource.rel_path,
            "start_s": round(cue.start_s, 6),
            "placed_sample": start,
            "clip_duration_s": round(len(processed) / SAMPLE_RATE, 6),
            "end_s": round(natural_end / SAMPLE_RATE, 6),
            "peak_before_master_dbfs": round(dsp.SFX_PEAK_DBFS, 2),
            "gain_db": _round(gain_db),
            "extends_past_own_shot": natural_end > int(round(cue.shot_end_s * SAMPLE_RATE)) + sample_tolerance,
            "tail_clipped_samples": tail_clipped,
        }
        sfx_rows.append(row)
        placed_sfx.append((row, start, kept_end))
        if tail_clipped:
            warnings.append(
                f"镜头 {cue.shot_id!r} 的音效尾音超出时间线 {tail_clipped} 个采样，仅在采样容差内截到片尾。"
            )

    # Shared speech-driven envelope: music and sfx breathe around the same voice placement.
    duck = dsp.build_duck_envelope(target_samples, speech_intervals) if speech_intervals else np.zeros(target_samples, dtype=np.float32)
    if music_bus is not None:
        music_bus = dsp.shape_music(music_bus, duck)
    if sfx_items:
        sfx_bus = dsp.shape_sfx(sfx_bus, duck)

    mix = voice_bus + (music_bus if music_bus is not None else 0.0) + sfx_bus
    mastered, combined_gain, master_info = dsp.master_mix(mix)

    # Write to a sibling temp file, verify the real WAV on disk, guard true peak, then publish.
    temp = output.parent / f".{output.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}.wav"
    guard_total_db = 0.0
    final_loudness: dict[str, float] | None = None
    try:
        for _attempt in range(5):
            write_pcm16(temp, mastered)
            header = read_wav_header(temp)
            expected = {
                "channels": CHANNELS,
                "sample_width": 2,
                "sample_rate": SAMPLE_RATE,
                "frames": target_samples,
            }
            if header != expected:
                raise AudioError(f"内部校验失败：写入 WAV 头部 {header} 与期望 {expected} 不一致。")
            measured = measure_file(temp, label="待发布 WAV")
            true_peak = finite_or_none(measured["true_peak_dbtp"])
            if true_peak is None or true_peak <= dsp.TRUE_PEAK_CEILING_DBTP:
                final_loudness = measured
                break
            # Rare inter-sample overshoot above the sample-peak limiter: trim statically and remeasure.
            trim_db = true_peak - (dsp.TRUE_PEAK_CEILING_DBTP - dsp.TP_GUARD_STEP_DB)
            scalar = np.float32(dsp.gain_from_db(-trim_db))
            mastered = (mastered * scalar).astype(np.float32)
            combined_gain = (combined_gain * scalar).astype(np.float32)
            guard_total_db -= trim_db
        else:
            raise AudioError(
                f"真峰值保护未能在 5 次内把输出压到 {dsp.TRUE_PEAK_CEILING_DBTP} dBTP 以下，未发布输出。"
            )
        if not overwrite and output.exists():
            raise AudioError(f"输出文件在渲染期间出现，未覆盖既有结果：{output}")
        try:
            with temp.open("rb") as handle:
                os.fsync(handle.fileno())
            os.replace(temp, output)
        except OSError as exc:
            raise AudioError(f"无法写入输出 WAV {output}：{exc}") from exc
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)

    if guard_total_db < -0.001:
        warnings.append(
            f"样本峰值限幅后仍有编码/量化真峰值超出上限，额外整体衰减 {-guard_total_db:.3f} dB；最终真峰值以复测为准。"
        )
        master_info["true_peak_guard_db"] = round(guard_total_db, 3)
    else:
        master_info["true_peak_guard_db"] = 0.0
    master_info["combined_gain_db"] = round(master_info["master_gain_db"] + guard_total_db, 3)
    final_loudness = measure_file(output, label="输出 WAV")

    # Measure delivered voice-over-music balance per voice cue using the exact shared master gain.
    for row, start, end in placed_voice:
        if music_bus is not None and end > start:
            v = voice_bus[start:end] * combined_gain[start:end, None]
            m = music_bus[start:end] * combined_gain[start:end, None]
            row["voice_over_music_rms_db"] = round(rms_db(v) - rms_db(m), 2)
        else:
            row["voice_over_music_rms_db"] = None
    ratios = [row["voice_over_music_rms_db"] for row in voice_rows if row["voice_over_music_rms_db"] is not None]
    voice_over_music = None
    if ratios:
        voice_over_music = {
            "min_db": round(float(min(ratios)), 2),
            "median_db": round(float(np.median(ratios)), 2),
            "by_shot": {row["shot_id"]: row["voice_over_music_rms_db"] for row in voice_rows if row["voice_over_music_rms_db"] is not None},
        }

    for row, start, end in placed_sfx:
        if end > start:
            stem = sfx_bus[start:end] * combined_gain[start:end, None]
            row["stem_peak_dbfs"] = _round(20.0 * math.log10(max(float(np.max(np.abs(stem))), 1e-9)), 2)
        else:
            row["stem_peak_dbfs"] = None

    if not spec.music and not voice_rows and not sfx_rows:
        warnings.append("时间线没有 music、voice 或 sfx，输出为等长静音 WAV。")

    report = {
        "module": "audio",
        "report_version": 1,
        "title": spec.title,
        "output_path": str(output.resolve()),
        "output_sha256": _sha256(output),
        "output_bytes": int(output.stat().st_size),
        "output_samples": target_samples,
        "output_duration_s": round(target_samples / SAMPLE_RATE, 6),
        "timeline_duration_s": duration_s,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "format": "pcm_s16le",
        "shots_count": spec.shots_count,
        "counts": {
            "voice_cues": len(voice_rows),
            "sfx_cues": len(sfx_rows),
            "music_tracks": 1 if music_report is not None else 0,
        },
        "policy": MIX_POLICY,
        "music": music_report,
        "voice_cues": voice_rows,
        "sfx_cues": sfx_rows,
        "voice_over_music": voice_over_music,
        "mastering": master_info,
        "loudness": {
            "integrated_lufs": _round(finite_or_none(final_loudness["integrated_lufs"])),
            "true_peak_dbtp": _round(finite_or_none(final_loudness["true_peak_dbtp"])),
            "lra_lu": _round(finite_or_none(final_loudness["lra_lu"])),
        },
        "warnings": warnings,
    }
    return report
