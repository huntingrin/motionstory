#!/usr/bin/env python3
"""Rerun the handoff case with real motionstory CLI and director.

This verifier is deliberately not named test_*.py so ordinary unittest discovery
does not run it as a static test. Run it explicitly with --ctx pointing to a
directory that contains sibling packages motionstory/ and director/, for
example the repository root or an isolated copy.

The verifier copies the committed handoff fixtures into a new working
directory and never edits the committed case files. It covers confirm, status,
stale-confirmation rejection, simulated user reconfirmation, plan, and the
timeline contract. It does not cover visual, audio, render, or an MP4.

Example:
    python3 skills/motionstory/tests/verify_handoff_flow.py \
        --ctx /path/to/context --workdir /path/to/new-workdir
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
HANDOFF = SKILL_ROOT / "cases" / "handoff"
V1_STATEMENT = "按这个方案做，确认 20 秒版本。"
V2_STATEMENT = "可以，按三分钟的改版做。"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_stdout(text: str) -> object | None:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


class Recorder:
    def __init__(self, ctx: Path, workdir: Path, project: Path) -> None:
        self.ctx = ctx
        self.workdir = workdir
        self.project = project
        self.steps: list[dict[str, object]] = []
        self.failures: list[str] = []

    def require(self, condition: bool, message: str) -> None:
        if not condition:
            self.failures.append(message)

    def run_cli(self, label: str, args: list[str]) -> dict[str, object]:
        argv = [sys.executable, "-m", "motionstory", *args]
        env = os.environ.copy()
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(self.ctx) if not existing else str(self.ctx) + os.pathsep + existing
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            argv, cwd=str(self.workdir), env=env, text=True, capture_output=True, check=False
        )
        shown_args = ["PROJECT" if item == str(self.project) else item for item in args]
        step: dict[str, object] = {
            "label": label,
            "command": ["python3", "-m", "motionstory", *shown_args],
            "exit": completed.returncode,
            "stdout_json": parse_stdout(completed.stdout),
            "stderr": completed.stderr.strip(),
        }
        self.steps.append(step)
        return step


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ctx", required=True, help="directory containing motionstory/ and director/ packages")
    parser.add_argument("--workdir", required=True, help="new empty path for this isolated verification run")
    args = parser.parse_args(argv)

    ctx = Path(args.ctx).expanduser().resolve()
    workdir = Path(args.workdir).expanduser().resolve()
    for module in ("motionstory", "director"):
        if not (ctx / module / "__main__.py").is_file():
            print(f"verify_handoff_flow: {ctx} 缺少 {module}/__main__.py", file=sys.stderr)
            return 2
    if workdir.exists():
        print(f"verify_handoff_flow: workdir 已存在，拒绝覆盖：{workdir}", file=sys.stderr)
        return 2

    workdir.mkdir(parents=True)
    project = workdir / "project"
    (project / "assets").mkdir(parents=True)
    shutil.copy2(HANDOFF / "assets" / "notes.md", project / "assets" / "notes.md")
    shutil.copy2(HANDOFF / "brief.v1.json", project / "brief.json")

    rec = Recorder(ctx, workdir, project)
    v1 = json.loads((HANDOFF / "brief.v1.json").read_text(encoding="utf-8"))
    v2 = json.loads((HANDOFF / "brief.v2.json").read_text(encoding="utf-8"))
    summary: dict[str, object] = {
        "context": str(ctx),
        "workdir": str(workdir),
        "fixtures": {
            "brief.v1.json": sha256(HANDOFF / "brief.v1.json"),
            "brief.v2.json": sha256(HANDOFF / "brief.v2.json"),
            "assets/notes.md": sha256(HANDOFF / "assets" / "notes.md"),
        },
        "simulated_user_statements": {"v1": V1_STATEMENT, "v2": V2_STATEMENT},
        "not_verified": ["real cross-assistant chat handoff", "real human confirmation", "visual", "audio", "render", "MP4", "audiovisual quality"],
    }

    try:
        # 1. Assistant reads the handoff draft; nothing is confirmed yet.
        step = rec.run_cli("brief v1 draft", ["brief", str(project)])
        rec.require(step["exit"] == 0, f"brief v1 exit={step['exit']}")
        brief_v1 = step["stdout_json"]
        rec.require(isinstance(brief_v1, dict) and brief_v1.get("valid") is True, "brief v1 should be valid")
        rec.require(isinstance(brief_v1, dict) and brief_v1.get("missing") == [], "brief v1 should have no missing fields")

        # 2. Simulated user confirms the 20 second baseline; beats are excluded.
        step = rec.run_cli("confirm v1", ["confirm", str(project), "--user-statement", V1_STATEMENT])
        rec.require(step["exit"] == 0, f"confirm v1 exit={step['exit']}")
        confirm_v1 = step["stdout_json"]
        rec.require(isinstance(confirm_v1, dict) and confirm_v1.get("version") == 1 and confirm_v1.get("recorded") is True, "confirm v1 should record version 1")
        rec.require(isinstance(confirm_v1, dict) and confirm_v1.get("user_statement") == V1_STATEMENT, "confirm v1 should keep the user's original words")
        rec.require(isinstance(confirm_v1, dict) and "beats" not in (confirm_v1.get("snapshot") or {}), "confirmation snapshot must not include beats")

        # 3. New assistant B can continue from status alone.
        step = rec.run_cli("status v1 current", ["status", str(project)])
        rec.require(step["exit"] == 0, f"status v1 exit={step['exit']}")
        status_v1 = step["stdout_json"]
        rec.require(isinstance(status_v1, dict), "status v1 should return JSON")
        if isinstance(status_v1, dict):
            confirmation = status_v1.get("confirmation") or {}
            rec.require(confirmation.get("current_version") == 1, "status v1 should show confirmation version 1")
            rec.require(confirmation.get("matches_brief") is True and confirmation.get("changed_fields") == [], "status v1 should match brief")
            rec.require(status_v1.get("can_plan") is True, "status v1 should be plannable at the brief and confirmation layer")

        # 4. B edits the brief to the 180 second fixed content.
        shutil.copy2(HANDOFF / "brief.v2.json", project / "brief.json")

        step = rec.run_cli("brief v2 edited", ["brief", str(project)])
        rec.require(step["exit"] == 0, f"brief v2 exit={step['exit']}")
        brief_v2 = step["stdout_json"]
        rec.require(isinstance(brief_v2, dict) and brief_v2.get("valid") is True, "edited v2 brief should be valid")

        # 5. The old confirmation is stale because duration_s changed.
        step = rec.run_cli("status v2 stale", ["status", str(project)])
        rec.require(step["exit"] == 0, f"status v2 stale exit={step['exit']}")
        status_stale = step["stdout_json"]
        rec.require(isinstance(status_stale, dict), "status stale should return JSON")
        if isinstance(status_stale, dict):
            confirmation = status_stale.get("confirmation") or {}
            rec.require(confirmation.get("current_version") == 1, "stale status should still show old version 1")
            rec.require(confirmation.get("matches_brief") is False, "stale status should not match brief")
            rec.require(confirmation.get("changed_fields") == ["duration_s"], "stale status should report duration_s as changed")
            rec.require(status_stale.get("can_plan") is False, "stale status must not be plannable")
            rec.require(any("确认已失效" in item for item in status_stale.get("blocking_plan") or []), "stale status should block on expired confirmation")

        # 6. plan must refuse the stale confirmation and leave no timeline.
        step = rec.run_cli("plan while stale", ["plan", str(project)])
        rec.require(step["exit"] != 0, "plan while stale must fail")
        rec.require("确认已失效" in str(step["stderr"]), "stale plan stderr should explain expired confirmation")
        rec.require("duration_s" in str(step["stderr"]), "stale plan stderr should name duration_s")
        rec.require(not (project / "timeline.json").exists(), "stale plan must not write timeline.json")

        # 7. Simulated user explicitly confirms the 180 second revision.
        step = rec.run_cli("reconfirm v2", ["confirm", str(project), "--user-statement", V2_STATEMENT])
        rec.require(step["exit"] == 0, f"confirm v2 exit={step['exit']}")
        confirm_v2 = step["stdout_json"]
        rec.require(isinstance(confirm_v2, dict) and confirm_v2.get("version") == 2 and confirm_v2.get("recorded") is True, "confirm v2 should record version 2")
        rec.require(isinstance(confirm_v2, dict) and confirm_v2.get("user_statement") == V2_STATEMENT, "confirm v2 should keep the user's original words")
        if isinstance(confirm_v2, dict):
            snapshot = confirm_v2.get("snapshot") or {}
            rec.require(snapshot.get("duration_s") == 180.0, "v2 snapshot should carry 180 seconds")
            rec.require("beats" not in snapshot, "v2 snapshot must not include beats")
            for key in ("title", "goal", "style", "requirements", "direction", "sources"):
                rec.require(snapshot.get(key) == v2.get(key), f"v2 snapshot {key} should match confirmed direction")

        step = rec.run_cli("status v2 current", ["status", str(project)])
        rec.require(step["exit"] == 0, f"status v2 current exit={step['exit']}")
        status_current = step["stdout_json"]
        if isinstance(status_current, dict):
            confirmation = status_current.get("confirmation") or {}
            rec.require(confirmation.get("current_version") == 2 and confirmation.get("matches_brief") is True, "v2 status should match confirmation version 2")
            rec.require(confirmation.get("changed_fields") == [], "v2 status should have no changed fields")
            rec.require(status_current.get("can_plan") is True, "v2 status should be plannable")

        # 8. plan now runs the real director and returns the 180 second timeline.
        step = rec.run_cli("plan v2", ["plan", str(project)])
        rec.require(step["exit"] == 0, f"plan v2 exit={step['exit']} stderr={step['stderr']}")
        plan_v2 = step["stdout_json"]
        rec.require(isinstance(plan_v2, dict) and plan_v2.get("planned") is True, "plan v2 should report planned")
        if isinstance(plan_v2, dict):
            rec.require(plan_v2.get("duration_s") == 180.0, "plan v2 should report 180 seconds")
            rec.require(plan_v2.get("shots") == len(v2["beats"]), "plan v2 shot count should match beats")
            rec.require(plan_v2.get("confirmation_version") == 2, "plan v2 should bind confirmation version 2")

        timeline_path = project / "timeline.json"
        rec.require(timeline_path.is_file(), "plan v2 should write timeline.json")
        timeline = json.loads(timeline_path.read_text(encoding="utf-8")) if timeline_path.is_file() else None
        if isinstance(timeline, dict):
            shots = timeline.get("shots") or []
            rec.require(timeline.get("duration_s") == 180.0, "timeline duration_s should be 180")
            for key in ("title", "style", "direction", "sources"):
                rec.require(timeline.get(key) == v2.get(key), f"timeline {key} should match brief")
            rec.require(timeline.get("music") == v2.get("music"), "timeline music should match brief")
            rec.require(len(shots) == len(v2["beats"]), "timeline shot count should equal beat count")
            rec.require(len({shot.get("id") for shot in shots}) == len(shots), "timeline shot ids should be unique")
            rec.require(all(isinstance(shot.get("id"), str) and shot["id"] for shot in shots), "shot ids should be non-empty strings")
            known_sources = {item["id"] for item in timeline.get("sources") or []}
            rec.require(known_sources == {"event-notes"}, "timeline should keep the event-notes source")
            rec.require(all((project / item["path"]).resolve().is_file() for item in timeline.get("sources") or []), "timeline source paths should resolve inside project")
            cursor = 0.0
            for index, (shot, beat) in enumerate(zip(shots, v2["beats"])):
                start = shot.get("start_s")
                end = shot.get("end_s")
                rec.require(isinstance(start, (int, float)) and isinstance(end, (int, float)), f"shot {index} needs numeric bounds")
                if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                    continue
                rec.require(abs(start - cursor) <= 1e-6, f"shot {index} should start at {cursor}, got {start}")
                rec.require(end > start, f"shot {index} should end after it starts")
                cursor = end
                for key in ("purpose", "title", "text", "source_ids", "show_source", "layout"):
                    rec.require(shot.get(key) == beat.get(key), f"shot {index} {key} should match beat")
                ids = shot.get("source_ids") or []
                rec.require(bool(ids) and all(item in known_sources for item in ids), f"shot {index} should cite only valid sources")
            rec.require(cursor == 180.0, f"last shot should end at 180.0, got {cursor}")
            summary["timeline"] = {
                "sha256": sha256(timeline_path),
                "duration_s": timeline.get("duration_s"),
                "shots": len(shots),
                "layout_counts": {layout: sum(1 for shot in shots if shot.get("layout") == layout) for layout in sorted({shot.get("layout") for shot in shots})},
                "shot_windows": [
                    {"id": shot.get("id"), "start_s": shot.get("start_s"), "end_s": shot.get("end_s"), "layout": shot.get("layout"), "title": shot.get("title")}
                    for shot in shots
                ],
            }
    except Exception as exc:  # keep the summary even if a command is malformed
        rec.failures.append(f"unexpected error: {exc}")

    summary["steps"] = rec.steps
    summary["failures"] = rec.failures
    summary["passed"] = not rec.failures
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
