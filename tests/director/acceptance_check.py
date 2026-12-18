#!/usr/bin/env python3
"""Run director on self-made briefs and write timelines + a verification summary.

Run:
    python3 tests/director/acceptance_check.py OUT_DIR
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import brief_payload, make_project, timeline_problems  # noqa: E402

from director import DirectorError, build_timeline, load_brief  # noqa: E402
from director.timing import beat_floor, ceil_ms  # noqa: E402


def summarize(name: str, brief: dict, timeline: dict, project: Path) -> dict:
    parsed = load_brief(project)
    floors_s = [ceil_ms(beat_floor(beat).total_s) / 1000.0 for beat in parsed.beats]
    problems = timeline_problems(timeline, brief)
    per_shot = []
    for i, (shot, floor_s) in enumerate(zip(timeline["shots"], floors_s)):
        duration = round(shot["end_s"] - shot["start_s"], 6)
        per_shot.append(
            {
                "id": shot["id"],
                "layout": shot["layout"],
                "start_s": shot["start_s"],
                "end_s": shot["end_s"],
                "duration_s": round(duration, 3),
                "floor_s": round(floor_s, 3),
                "floor_covered": duration + 1e-6 >= floor_s,
                "purpose": shot["purpose"],
                "source_ids": shot["source_ids"],
                "show_source": shot["show_source"],
                "image": shot.get("image"),
                "voice": bool(shot.get("voice")),
                "sfx": bool(shot.get("sfx")),
            }
        )
    known = {source["id"] for source in timeline["sources"]}
    referenced = {sid for shot in timeline["shots"] for sid in shot["source_ids"]}
    floor_ok = all(item["floor_covered"] for item in per_shot)
    citations_ok = referenced <= known and all(shot["source_ids"] for shot in timeline["shots"])
    total_duration = round(sum(item["duration_s"] for item in per_shot), 3)
    return {
        "name": name,
        "ok": not problems and floor_ok and citations_ok,
        "brief_duration_s": brief["duration_s"],
        "timeline_duration_s": timeline["duration_s"],
        "sum_shot_duration_s": total_duration,
        "shot_count": len(timeline["shots"]),
        "source_count": len(timeline["sources"]),
        "citations_total": sum(len(item["source_ids"]) for item in per_shot),
        "show_source_true_shots": [item["id"] for item in per_shot if item["show_source"]],
        "unreferenced_sources": sorted(known - referenced),
        "floor_covered_all": floor_ok,
        "citations_ok": citations_ok,
        "contract_problems": problems,
        "duration_s_min": min(item["duration_s"] for item in per_shot),
        "duration_s_max": max(item["duration_s"] for item in per_shot),
        "per_shot": per_shot,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: acceptance_check.py OUT_DIR", file=sys.stderr)
        return 2
    out_dir = Path(argv[1])
    timeline_dir = out_dir / "timelines"
    timeline_dir.mkdir(parents=True, exist_ok=True)

    summary: dict = {
        "note": "self-made synthetic briefs; demonstrates director module alone, not cross-module integration",
        "feasible": {},
        "infeasible": {},
        "controls": {},
    }
    all_ok = True
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        scenarios = [
            ("night_study_150", brief_payload("night_study", 150.0)),
            ("night_study_180", brief_payload("night_study", 180.0)),
            ("night_study_90", brief_payload("night_study", 90.0)),
            ("repair_cafe_150", brief_payload("repair_cafe", 150.0)),
            ("repair_cafe_180", brief_payload("repair_cafe", 180.0)),
        ]
        skew = brief_payload("night_study", 150.0)
        skew["beats"][3]["weight"] = 5.0
        skew["beats"][4]["weight"] = 0.4
        skew["beats"][5]["weight"] = 5.0
        scenarios.append(("night_study_weight_skew_150", skew))
        hidden = brief_payload("night_study", 150.0)
        hidden["beats"][3]["show_source"] = False
        hidden["beats"][9]["show_source"] = False
        scenarios.append(("night_study_hidden_attribution_150", hidden))

        timelines: dict[str, dict] = {}
        for name, brief in scenarios:
            project = make_project(base, brief, name)
            timeline = build_timeline(project)
            timelines[name] = timeline
            (timeline_dir / f"{name}.timeline.json").write_text(
                json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            record = summarize(name, brief, timeline, project)
            summary["feasible"][name] = record
            all_ok = all_ok and record["ok"]
            print(f"{name}: ok={record['ok']} shots={record['shot_count']} total={record['sum_shot_duration_s']} min={record['duration_s_min']} max={record['duration_s_max']} problems={len(record['contract_problems'])}")

        for name, brief in (("night_study_30", brief_payload("night_study", 30.0)), ("night_study_600", brief_payload("night_study", 600.0)), ("repair_cafe_600", brief_payload("repair_cafe", 600.0))):
            project = make_project(base, brief, name)
            try:
                build_timeline(project)
                summary["infeasible"][name] = {"ok": False, "unexpected": "no error"}
                all_ok = False
            except DirectorError as exc:
                expected_kind = "below_floor" if brief["duration_s"] < 60 else "above_capacity"
                text = "\n".join(exc.issues)
                matched = ("不足以容纳" in text and "请延长 duration_s" in text) if expected_kind == "below_floor" else ("超过当前分镜的舒适容量" in text and "机械拉长或留下空白" in text)
                summary["infeasible"][name] = {"ok": matched, "kind": expected_kind, "issues": list(exc.issues)}
                all_ok = all_ok and matched
                print(f"{name}: expected_error ok={matched} :: {exc.issues[0]}")

        base150 = timelines["night_study_150"]
        hidden150 = timelines["night_study_hidden_attribution_150"]
        timings_equal = [(s["start_s"], s["end_s"]) for s in base150["shots"]] == [(s["start_s"], s["end_s"]) for s in hidden150["shots"]]
        citations_equal = [s["source_ids"] for s in base150["shots"]] == [s["source_ids"] for s in hidden150["shots"]]
        flags_changed = [(i, a["show_source"], b["show_source"]) for i, (a, b) in enumerate(zip(base150["shots"], hidden150["shots"])) if a["show_source"] != b["show_source"]]
        summary["controls"]["hide_attribution_keeps_citations_and_timing"] = {
            "ok": timings_equal and citations_equal and len(flags_changed) == 2,
            "timings_equal": timings_equal,
            "citations_equal": citations_equal,
            "show_flag_changes": [{"shot_index": i, "before": a, "after": b} for i, a, b in flags_changed],
        }
        all_ok = all_ok and summary["controls"]["hide_attribution_keeps_citations_and_timing"]["ok"]

        def ratios(target: str, source: str = "night_study_150") -> list[float]:
            a = timelines[source]["shots"]
            b = timelines[target]["shots"]
            return [round(((y["end_s"] - y["start_s"]) / (x["end_s"] - x["start_s"])), 3) for x, y in zip(a, b)]

        up = ratios("night_study_180")
        down = ratios("night_study_90")
        summary["controls"]["duration_change_reflows"] = {
            "ok": max(up) - min(up) > 0.05 and max(down) - min(down) > 0.05,
            "night_180_over_150_per_shot": up,
            "night_90_over_150_per_shot": down,
            "interpretation": "ratios differ across shots; not a uniform multiplier",
        }
        all_ok = all_ok and summary["controls"]["duration_change_reflows"]["ok"]
        print(f"controls: hide_attribution ok={summary['controls']['hide_attribution_keeps_citations_and_timing']['ok']} reflow ok={summary['controls']['duration_change_reflows']['ok']} ratios_180={up}")

    summary["all_ok"] = all_ok
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"all_ok={all_ok}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
