"""Command line entry: python3 -m audio PROJECT OUTPUT_WAV [--report REPORT_JSON] [--force]."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

from .engine import render_audio
from .errors import AudioError


def _report_target(raw: str, output: Path, overwrite: bool) -> Path:
    report = Path(raw).expanduser()
    if report.resolve() == output.resolve():
        raise AudioError("--report 不能与输出 WAV 使用同一路径；请为报告指定新的 .json 路径。")
    if report.exists():
        if report.is_dir():
            raise AudioError(f"报告路径是目录而不是 JSON 文件：{report}")
        if not overwrite:
            raise AudioError(f"报告文件已存在，未覆盖既有结果：{report}；请换新路径或显式加 --force。")
    try:
        report.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AudioError(f"无法创建报告目录 {report.parent}：{exc}") from exc
    return report


def _write_report(report_path: Path, report: dict, overwrite: bool) -> None:
    if report_path.exists() and not overwrite:
        raise AudioError(f"报告文件已存在，未覆盖既有结果：{report_path}")
    temp = report_path.parent / f".{report_path.name}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    try:
        with temp.open("w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, report_path)
    except (OSError, ValueError) as exc:
        raise AudioError(f"无法写入报告 {report_path}：{exc}") from exc
    finally:
        if temp.exists():
            temp.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m audio",
        description="读取 PROJECT/timeline.json，按镜头时间混入本地 voice、music、sfx，输出等长 48 kHz 立体声 16 位 WAV。",
    )
    parser.add_argument("project", help="工程目录（包含 timeline.json 与素材）")
    parser.add_argument("output_wav", help="输出 WAV 路径（默认保留既有文件，不覆盖）")
    parser.add_argument("--report", metavar="REPORT_JSON", help="可选：写出实测报告 JSON（同样默认不覆盖）")
    parser.add_argument("--force", action="store_true", help="显式允许覆盖已存在的输出 WAV 或报告 JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        output = Path(args.output_wav).expanduser()
        report_path = _report_target(args.report, output, args.force) if args.report else None
        report = render_audio(args.project, output, overwrite=args.force)
        if report_path is not None:
            _write_report(report_path, report, args.force)
    except AudioError as exc:
        print(f"audio: 错误：{exc}", file=sys.stderr)
        return 1
    loudness = report.get("loudness", {})
    lufs = loudness.get("integrated_lufs")
    peak = loudness.get("true_peak_dbtp")
    print(
        f"audio: 已生成 {output}（{report['output_samples']} 采样 / {report['output_duration_s']:.3f}s，"
        f"{lufs if lufs is not None else '静音'} LUFS，{peak if peak is not None else '静音'} dBTP）"
    )
    if report_path is not None:
        print(f"audio: 报告 {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
