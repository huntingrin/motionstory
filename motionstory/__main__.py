"""Entry point for python3 -m motionstory."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .commands import dispatch
from .errors import MotionstoryError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m motionstory",
        description="管理 motionstory 工程的草案、用户确认、可编辑时间线与 MP4 合成。",
    )
    parser.add_argument("--version", action="version", version=f"motionstory {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    brief = subparsers.add_parser("brief", help="生成或读取 brief.json 草案与待问项")
    brief.add_argument("project", metavar="PROJECT")

    status = subparsers.add_parser("status", help="只读查看工程进度与缺项")
    status.add_argument("project", metavar="PROJECT")

    confirm = subparsers.add_parser("confirm", help="记录用户对当前需求与方向的明确确认")
    confirm.add_argument("project", metavar="PROJECT")
    confirm.add_argument(
        "--user-statement",
        dest="user_statement",
        default=None,
        metavar="TEXT",
        help="用户明确确认需求与方向的原始表述",
    )

    plan = subparsers.add_parser("plan", help="校验当前确认并调用 director 生成 timeline.json")
    plan.add_argument("project", metavar="PROJECT")

    render = subparsers.add_parser("render", help="按当前时间线调用 visual 与 audio 并用 FFmpeg 合成 MP4")
    render.add_argument("project", metavar="PROJECT")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = dispatch(args.command, args.project, getattr(args, "user_statement", None))
    except MotionstoryError as exc:
        print(f"motionstory: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"motionstory: 文件或进程操作失败：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
