"""Command line entry: python3 -m director PROJECT OUTPUT_JSON."""

from __future__ import annotations

import sys

from .errors import DirectorError
from .planner import build_timeline, write_timeline

USAGE = "用法: python3 -m director PROJECT OUTPUT_JSON"


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print(USAGE, file=sys.stderr)
        return 2
    project, output = args
    try:
        timeline = build_timeline(project)
        write_timeline(timeline, output)
    except DirectorError as exc:
        for issue in exc.issues:
            print(f"director: {issue}", file=sys.stderr)
        return 1
    print(f"director: 已生成 {output}（{len(timeline['shots'])} 镜，{timeline['duration_s']:g} 秒）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
