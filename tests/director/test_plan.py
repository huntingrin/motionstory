"""Timeline contract, source/display separation, validation and CLI behaviour."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import REPO_ROOT, brief_payload, make_project, single_brief, timeline_problems  # noqa: E402

from director import DirectorError, build_timeline  # noqa: E402


class ProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self._counter = 0

    def fresh_name(self, prefix: str = "project") -> str:
        self._counter += 1
        return f"{prefix}_{self._counter}"

    def project(self, brief: dict, name: str | None = None, **kwargs: object) -> Path:
        return make_project(self.tmp, brief, name or self.fresh_name(), **kwargs)

    def plan(self, brief: dict, **kwargs: object) -> dict:
        return build_timeline(self.project(brief, **kwargs))

    def issues_for_payload(self, payload: dict) -> str:
        """Write an arbitrary payload over a project that has all night-study assets."""
        project = make_project(self.tmp, brief_payload("night_study", 150.0), self.fresh_name("invalid"))
        (project / "brief.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with self.assertRaises(DirectorError) as caught:
            build_timeline(project)
        self.assertTrue(caught.exception.issues)
        return "\n".join(caught.exception.issues)

    def assert_issues(self, payload: dict, *needles: str) -> str:
        text = self.issues_for_payload(payload)
        for needle in needles:
            self.assertIn(needle, text)
        return text


class TimelineContent(ProjectCase):
    def test_editable_timeline_keeps_brief_content_and_contract(self) -> None:
        brief = brief_payload("night_study", 150.0)
        timeline = self.plan(brief)
        self.assertEqual(timeline_problems(timeline, brief), [])
        self.assertEqual(
            list(timeline.keys()),
            ["title", "duration_s", "style", "direction", "sources", "music", "shots"],
        )
        self.assertEqual(timeline["title"], "夜里还亮着的窗")
        self.assertEqual(timeline["music"], "低音钢琴缓慢铺底")
        self.assertEqual(timeline["sources"], brief["sources"])
        self.assertEqual(len(timeline["shots"]), len(brief["beats"]))
        self.assertEqual(timeline["shots"][1]["layout"], "image")
        self.assertEqual(timeline["shots"][1]["image"], "assets/window.svg")
        self.assertEqual(timeline["shots"][1]["sfx"], "翻书声")
        self.assertNotIn("voice", timeline["shots"][1])
        self.assertNotIn("image", timeline["shots"][0])
        self.assertEqual(timeline["shots"][3]["voice"], "assets/voice/S4.wav")
        self.assertIs(timeline["shots"][3]["show_source"], True)
        self.assertEqual(timeline["shots"][6]["layout"], "evidence")
        self.assertEqual(timeline["shots"][6]["image"], "assets/log.svg")
        for shot in timeline["shots"]:
            self.assertNotIn("weight", shot)
            self.assertIsInstance(shot["id"], str)
            self.assertIsInstance(shot["start_s"], (int, float))
            self.assertIsInstance(shot["end_s"], (int, float))

        repair = brief_payload("repair_cafe", 150.0)
        repair_timeline = self.plan(repair)
        self.assertEqual(timeline_problems(repair_timeline, repair), [])
        self.assertNotIn("music", repair_timeline)

    def test_source_index_and_show_flag_are_independent(self) -> None:
        brief = brief_payload("night_study", 150.0)
        brief["beats"][0]["source_ids"] = ["S1", "S2", "S14"]
        brief["beats"][0]["show_source"] = False
        brief["beats"][3]["source_ids"] = ["S4"]
        brief["beats"][3]["show_source"] = False
        brief["beats"][5]["source_ids"] = ["S6"]
        brief["beats"][5]["show_source"] = True
        timeline = self.plan(brief)
        self.assertEqual(timeline_problems(timeline, brief), [])
        self.assertEqual(timeline["shots"][0]["source_ids"], ["S1", "S2", "S14"])
        self.assertIs(timeline["shots"][0]["show_source"], False)
        self.assertEqual(timeline["shots"][3]["source_ids"], ["S4"])
        self.assertIs(timeline["shots"][3]["show_source"], False)
        self.assertEqual(timeline["shots"][5]["source_ids"], ["S6"])
        self.assertIs(timeline["shots"][5]["show_source"], True)
        self.assertEqual(timeline["sources"], brief["sources"])

        # Hiding on-screen attribution changes only the flag; citations and pacing stay intact.
        revised = copy.deepcopy(brief)
        revised["beats"][5]["show_source"] = False
        revised["beats"][3]["show_source"] = False
        revised_timeline = self.plan(revised)
        self.assertEqual(
            [(s["start_s"], s["end_s"]) for s in revised_timeline["shots"]],
            [(s["start_s"], s["end_s"]) for s in timeline["shots"]],
        )
        for before, after in zip(timeline["shots"], revised_timeline["shots"]):
            self.assertEqual(after["source_ids"], before["source_ids"])
            self.assertEqual(after["show_source"], revised["beats"][int(after["id"].split("_")[1]) - 1]["show_source"])
        self.assertEqual(revised_timeline["sources"], brief["sources"])
        self.assertIsNone(next((s for s in revised_timeline["shots"] if s["show_source"] is True and s["source_ids"] == ["S6"]), None))

    def test_unreferenced_sources_remain_in_index(self) -> None:
        brief = brief_payload("repair_cafe", 150.0)
        brief["sources"].append({"id": "R-extra", "path": "raw/R_extra.txt"})
        timeline = self.plan(brief)
        self.assertEqual(timeline["sources"], brief["sources"])
        referenced = {sid for shot in timeline["shots"] for sid in shot["source_ids"]}
        self.assertNotIn("R-extra", referenced)
        self.assertEqual(len(timeline["sources"]), 12)

    def test_missing_or_unknown_source_reference_is_actionable(self) -> None:
        brief = brief_payload("night_study", 150.0)
        brief["beats"][9]["source_ids"] = ["S10", "S99", "X7"]
        brief["beats"][4]["source_ids"] = []
        text = self.assert_issues(brief)
        self.assertIn("beats[9].source_ids[1]", text)
        self.assertIn("S99", text)
        self.assertIn("beats[9].source_ids[2]", text)
        self.assertIn("X7", text)
        self.assertIn("beats[4].source_ids 不能为空", text)

    def test_empty_title_is_allowed_for_pure_visual_and_text_led_layouts(self) -> None:
        image_brief = single_brief("image", duration_s=4.0, title="", text="")
        image_timeline = self.plan(image_brief)
        self.assertEqual(image_timeline["shots"][0]["title"], "")
        self.assertEqual(image_timeline["shots"][0]["text"], "")
        self.assertEqual(timeline_problems(image_timeline, image_brief), [])

        quote_brief = single_brief("quote", duration_s=4.0, title="", text="只有一句引语。")
        quote_timeline = self.plan(quote_brief)
        self.assertEqual(quote_timeline["shots"][0]["layout"], "quote")
        self.assertEqual(quote_timeline["shots"][0]["title"], "")
        self.assertEqual(quote_timeline["shots"][0]["text"], "只有一句引语。")
        self.assertEqual(timeline_problems(quote_timeline, quote_brief), [])


class Validation(ProjectCase):
    def test_missing_project_and_brief(self) -> None:
        missing = self.tmp / "does_not_exist"
        with self.assertRaises(DirectorError) as caught:
            build_timeline(missing)
        self.assertIn("工程目录不存在", "\n".join(caught.exception.issues))

        empty = self.tmp / "empty_project"
        empty.mkdir()
        with self.assertRaises(DirectorError) as caught:
            build_timeline(empty)
        text = "\n".join(caught.exception.issues)
        self.assertIn("缺少创作草案", text)
        self.assertIn("brief.json", text)

    def test_malformed_json_and_non_object(self) -> None:
        project = self.tmp / "broken"
        project.mkdir()
        (project / "brief.json").write_text("{ not json", encoding="utf-8")
        with self.assertRaises(DirectorError) as caught:
            build_timeline(project)
        self.assertIn("不是合法 JSON", "\n".join(caught.exception.issues))

        (project / "brief.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(DirectorError) as caught:
            build_timeline(project)
        self.assertIn("顶层必须是 JSON 对象", "\n".join(caught.exception.issues))

    def test_top_level_required_fields(self) -> None:
        for key in ("title", "goal", "duration_s", "style", "requirements", "direction", "sources", "beats"):
            with self.subTest(key=key):
                payload = brief_payload("night_study", 150.0)
                payload.pop(key)
                self.assert_issues(payload, f"缺少字段 {key}")

    def test_top_level_types_and_values(self) -> None:
        cases = [
            ("duration string", "duration_s", "150", "duration_s 必须是有限数值"),
            ("duration zero", "duration_s", 0, "duration_s 必须大于 0"),
            ("duration negative", "duration_s", -3, "duration_s 必须大于 0"),
            ("duration bool", "duration_s", True, "duration_s 必须是有限数值"),
            ("title number", "title", 123, "字段 title 必须是字符串"),
            ("title blank", "title", "   ", "字段 title 不能为空"),
            ("goal empty", "goal", "", "字段 goal 不能为空"),
            ("style null", "style", None, "字段 style 必须是字符串"),
            ("direction list", "direction", [], "字段 direction 必须是字符串"),
            ("requirements number", "requirements", 5, "字段 requirements 必须是字符串"),
            ("music empty", "music", "", "music 提供时必须是非空字符串"),
            ("sources object", "sources", {}, "字段 sources 必须是数组"),
            ("beats string", "beats", "x", "字段 beats 必须是数组"),
            ("beats empty", "beats", [], "字段 beats 不能为空"),
        ]
        for label, key, value, needle in cases:
            with self.subTest(label=label):
                payload = brief_payload("night_study", 150.0)
                payload[key] = value
                self.assert_issues(payload, needle)

    def test_beat_required_fields(self) -> None:
        for key in ("purpose", "title", "text", "source_ids", "show_source", "layout", "weight"):
            with self.subTest(key=key):
                payload = brief_payload("night_study", 150.0)
                payload["beats"][0].pop(key)
                self.assert_issues(payload, "beats[0]", f"缺少字段 {key}")

    def test_beat_types_and_values(self) -> None:
        cases = [
            ("weight zero", lambda b: b.update(weight=0), "beats[0].weight 必须大于 0"),
            ("weight negative", lambda b: b.update(weight=-1), "beats[0].weight 必须大于 0"),
            ("weight string", lambda b: b.update(weight="1.2"), "beats[0].weight 必须是有限数值"),
            ("weight bool", lambda b: b.update(weight=True), "beats[0].weight 必须是有限数值"),
            ("show_source string", lambda b: b.update(show_source="false"), "beats[0].show_source 必须是布尔值"),
            ("show_source int", lambda b: b.update(show_source=1), "beats[0].show_source 必须是布尔值"),
            ("source_ids string", lambda b: b.update(source_ids="S1"), "beats[0].source_ids 必须是字符串数组"),
            ("source_ids empty", lambda b: b.update(source_ids=[]), "beats[0].source_ids 不能为空"),
            ("source_ids element", lambda b: b.update(source_ids=["S1", 2]), "beats[0].source_ids[1] 必须是非空字符串"),
            ("purpose blank", lambda b: b.update(purpose="  "), "beats[0].purpose 不能为空"),
            ("purpose type", lambda b: b.update(purpose=7), "beats[0].purpose 必须是字符串"),
            ("text type", lambda b: b.update(text=None), "beats[0].text 必须是字符串"),
            ("voice null", lambda b: b.update(voice=None), "beats[0].voice 提供时必须是字符串"),
            ("voice empty", lambda b: b.update(voice=""), "beats[0].voice 提供时不能为空字符串"),
            ("sfx number", lambda b: b.update(sfx=3), "beats[0].sfx 提供时必须是字符串"),
            ("image empty", lambda b: b.update(image=""), "beats[0].image 提供时不能为空字符串"),
        ]
        for label, mutate, needle in cases:
            with self.subTest(label=label):
                payload = brief_payload("night_study", 150.0)
                mutate(payload["beats"][0])
                self.assert_issues(payload, needle)

    def test_sources_validation(self) -> None:
        cases: list[tuple[str, object, str]] = [
            ("empty list", [], "sources 不能为空：至少需要一项工程内的本地原料"),
            ("item not object", ["raw/x.txt"], "sources[0] 必须是含 id 与 path 的对象"),
        ]
        for label, raw_sources, needle in cases:
            with self.subTest(label=label):
                payload = brief_payload("night_study", 150.0)
                payload["sources"] = raw_sources
                self.assert_issues(payload, needle)

        mutations = [
            ("duplicate id", lambda s: s[1].update(id="S1"), "sources[1].id 与其他原料重复: S1"),
            ("missing id", lambda s: s[0].pop("id"), "sources[0] 缺少字段 id"),
            ("empty id", lambda s: s[0].update(id="  "), "sources[0].id 必须是非空字符串"),
            ("missing path", lambda s: s[0].pop("path"), "sources[0] 缺少字段 path"),
            ("path type", lambda s: s[0].update(path=12), "sources[0].path 必须是字符串"),
            ("absolute path", lambda s: s[0].update(path=str(self.tmp / "abs.txt")), "相对工程根目录的素材路径"),
            ("tilde path", lambda s: s[0].update(path="~/not-allowed.txt"), "相对工程根目录的素材路径"),
            ("traversal path", lambda s: s[0].update(path="../outside.txt"), "不能跳出工程根目录"),
            ("missing file", lambda s: s[0].update(path="raw/nope.txt"), "指向的本地素材不存在或不是文件: raw/nope.txt"),
            ("directory path", lambda s: s[0].update(path="raw"), "指向的本地素材不存在或不是文件: raw"),
        ]
        for label, mutate, needle in mutations:
            with self.subTest(label=label):
                payload = brief_payload("night_study", 150.0)
                mutate(payload["sources"])
                self.assert_issues(payload, needle)

    def test_beat_image_validation(self) -> None:
        payload = brief_payload("night_study", 150.0)
        payload["beats"][1].pop("image")
        self.assert_issues(payload, "beats[1].image 缺失：layout 为 image 时必须提供工程内图片路径")

        cases = [
            ("missing image file", "assets/nope.svg", "指向的本地素材不存在或不是文件"),
            ("absolute image", "/tmp/not-in-project.svg", "相对工程根目录的素材路径"),
            ("traversal image", "../escape.svg", "不能跳出工程根目录"),
            ("tilde image", "~/escape.svg", "相对工程根目录的素材路径"),
        ]
        for label, image, needle in cases:
            with self.subTest(label=label):
                payload = brief_payload("night_study", 150.0)
                payload["beats"][4]["image"] = image
                text = self.assert_issues(payload, "beats[4].image")
                self.assertIn(needle, text)

    def test_voice_must_be_readable_local_audio(self) -> None:
        missing = brief_payload("night_study", 150.0)
        missing["beats"][0]["voice"] = "assets/voice/missing.wav"
        self.assert_issues(missing, "beats[0].voice", "指向的本地素材不存在或不是文件: assets/voice/missing.wav")

        absolute = brief_payload("night_study", 150.0)
        absolute["beats"][0]["voice"] = str(self.tmp / "outside.wav")
        self.assert_issues(absolute, "beats[0].voice", "必须是相对工程根目录的素材路径")

        traversal = brief_payload("night_study", 150.0)
        traversal["beats"][0]["voice"] = "../outside.wav"
        self.assert_issues(traversal, "beats[0].voice", "不能跳出工程根目录")

        directory = brief_payload("night_study", 150.0)
        directory["beats"][0]["voice"] = "assets/voice"
        self.assert_issues(directory, "beats[0].voice", "指向的本地素材不存在或不是文件: assets/voice")

        project = make_project(self.tmp, brief_payload("night_study", 150.0), "bad_audio")
        (project / "assets/voice/S1.wav").write_text("this is not audio\n", encoding="utf-8")
        with self.assertRaises(DirectorError) as caught:
            build_timeline(project)
        text = "\n".join(caught.exception.issues)
        self.assertIn("beats[0].voice", text)
        self.assertIn("assets/voice/S1.wav", text)
        self.assertIn("无法测量真实音频时长", text)

    def test_multiple_issues_are_reported_together(self) -> None:
        payload = brief_payload("night_study", 150.0)
        payload["duration_s"] = -1
        payload["beats"][0]["weight"] = 0
        payload["beats"][0]["show_source"] = "yes"
        payload["beats"][9]["source_ids"] = ["S10", "S99"]
        payload["sources"][2]["path"] = "raw/gone.txt"
        text = self.issues_for_payload(payload)
        for needle in ("duration_s 必须大于 0", "beats[0].weight 必须大于 0", "beats[0].show_source 必须是布尔值", "sources[2].path", "raw/gone.txt"):
            self.assertIn(needle, text)
        self.assertGreaterEqual(len([line for line in text.splitlines() if line.strip()]), 5)

    def test_failed_validation_does_not_touch_brief_or_create_files(self) -> None:
        payload = brief_payload("night_study", 150.0)
        payload["duration_s"] = "150"
        payload["beats"][2]["source_ids"] = ["S404"]
        project = make_project(self.tmp, brief_payload("night_study", 150.0), "readonly")
        brief_path = project / "brief.json"
        brief_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        before_text = brief_path.read_text(encoding="utf-8")
        before_files = sorted(str(p.relative_to(project)) for p in project.rglob("*"))
        with self.assertRaises(DirectorError):
            build_timeline(project)
        self.assertEqual(brief_path.read_text(encoding="utf-8"), before_text)
        self.assertEqual(sorted(str(p.relative_to(project)) for p in project.rglob("*")), before_files)


class CliBehaviour(ProjectCase):
    def run_cli(self, *args: object, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "director", *[str(a) for a in args]],
            cwd=cwd, text=True, capture_output=True, timeout=60,
        )

    def test_cli_success_writes_utf8_timeline_atomically(self) -> None:
        brief = brief_payload("night_study", 150.0)
        project = self.project(brief)
        output = self.tmp / "out" / "nested" / "timeline.json"
        result = self.run_cli(project, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("director:", result.stdout)
        self.assertIn("已生成", result.stdout)
        self.assertTrue(output.is_file())
        self.assertEqual([p.name for p in output.parent.iterdir()], ["timeline.json"])
        raw = output.read_text(encoding="utf-8")
        self.assertIn("灯还亮着", raw)
        self.assertNotIn("\\u706f", raw)
        timeline = json.loads(raw)
        self.assertEqual(timeline, build_timeline(project))
        self.assertEqual(timeline_problems(timeline, brief), [])

    def test_cli_failure_returns_nonzero_and_preserves_existing_output(self) -> None:
        brief = brief_payload("night_study", 150.0)
        brief["beats"][9]["source_ids"] = ["S99"]
        project = self.project(brief)
        out_dir = self.tmp / "existing"
        out_dir.mkdir()
        output = out_dir / "timeline.json"
        output.write_text('{"keep": true}\n', encoding="utf-8")
        result = self.run_cli(project, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("director:", result.stderr)
        self.assertIn("beats[9].source_ids[0]", result.stderr)
        self.assertIn("S99", result.stderr)
        self.assertEqual(output.read_text(encoding="utf-8"), '{"keep": true}\n')
        self.assertEqual([p.name for p in out_dir.iterdir()], ["timeline.json"])

        fresh = self.tmp / "never_written" / "timeline.json"
        result = self.run_cli(project, fresh)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(fresh.exists())

    def test_cli_infeasible_duration_reports_reason(self) -> None:
        project = self.project(brief_payload("night_study", 30.0))
        output = self.tmp / "short" / "timeline.json"
        result = self.run_cli(project, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("不足以容纳", result.stderr)
        self.assertIn("请延长 duration_s", result.stderr)
        self.assertFalse(output.exists())

        project = self.project(brief_payload("night_study", 600.0))
        result = self.run_cli(project, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("超过当前分镜的舒适容量", result.stderr)
        self.assertIn("机械拉长或留下空白", result.stderr)
        self.assertFalse(output.exists())

    def test_cli_missing_brief_and_usage_errors(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        output = self.tmp / "out.json"
        result = self.run_cli(empty, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("缺少创作草案", result.stderr)
        self.assertFalse(output.exists())

        for args in ((), ("only-project",), ("a", "b", "c")):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("python3 -m director PROJECT OUTPUT_JSON", result.stderr)

    def test_cli_replan_updates_timeline_after_duration_change(self) -> None:
        brief = brief_payload("night_study", 150.0)
        project = self.project(brief)
        output = project / "timeline.json"
        first = self.run_cli(project, output)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["shots"][-1]["end_s"], 150.0)

        brief["duration_s"] = 180.0
        (project / "brief.json").write_text(json.dumps(brief, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        second = self.run_cli(project, output)
        self.assertEqual(second.returncode, 0, second.stderr)
        timeline = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(timeline_problems(timeline, brief), [])
        self.assertEqual(timeline["duration_s"], 180.0)
        self.assertEqual(timeline["shots"][-1]["end_s"], 180.0)
        self.assertEqual(sorted(p.name for p in project.iterdir() if p.name.startswith(".")), [])

    def test_cli_handles_local_paths_with_spaces_and_chinese(self) -> None:
        project = make_project(self.tmp, brief_payload("repair_cafe", 180.0), "工程 样本")
        output = self.tmp / "交付 目录" / "时间线 180.json"
        result = self.run_cli(project, output)
        self.assertEqual(result.returncode, 0, result.stderr)
        timeline = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(timeline["duration_s"], 180.0)
        self.assertEqual(len(timeline["shots"]), 11)


if __name__ == "__main__":
    unittest.main()
