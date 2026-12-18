"""Command entry: python3 -m visual PROJECT OUTPUT_MP4."""

from __future__ import annotations

import argparse
import json
import sys

from .encoder import render_project_video
from .errors import VisualError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m visual",
        description="读取 PROJECT/timeline.json，渲染 1920x1080 30 fps 无声 H.264 MP4。",
    )
    parser.add_argument("project", help="工程目录，内含 timeline.json 与相对素材")
    parser.add_argument("output", help="输出 MP4 路径，必须尚不存在")
    args = parser.parse_args(argv)
    try:
        summary = render_project_video(args.project, args.output)
    except VisualError as exc:
        print(f"visual: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"visual: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("visual: 已中断，未发布输出文件。", file=sys.stderr)
        return 130
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
