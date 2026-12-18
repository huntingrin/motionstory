"""Behavior tests for brief, confirm, and status. No sibling module is present."""

from __future__ import annotations

import copy
import unittest

import support


class BriefConfirmStatusTests(support.CliCase):
    def test_brief_creates_template_once_then_reads_without_overwriting(self) -> None:
        created = self.ok("brief", str(self.project))
        self.assertTrue(created["created"])
        self.assertFalse(created["valid"])
        self.assertEqual(created["brief_path"], "brief.json")
        self.assertEqual(created["draft"]["beats"], [])
        missing = "\n".join(created["missing"])
        for field in ("brief.title", "brief.goal", "brief.duration_s", "brief.style", "brief.requirements", "brief.direction", "brief.sources"):
            self.assertIn(field, missing)
        questions = "\n".join(created["pending_questions"])
        self.assertIn("影片标题是什么", questions)
        self.assertIn("目标时长是多少秒", questions)
        self.assertIn("至少一份本地原料", questions)
        self.assertEqual(self.confirmations(), [])
        self.assertEqual(support.read_json(self.project / "brief.json"), created["draft"])

        brief = support.sample_brief(self.project, title="助手一写的草案")
        raw = (self.project / "brief.json").read_bytes()
        read_again = self.ok("brief", str(self.project))
        self.assertFalse(read_again["created"])
        self.assertTrue(read_again["valid"])
        self.assertEqual(read_again["draft"], brief)
        self.assertTrue(any("尚未确认" in q for q in read_again["pending_questions"]))
        self.assertEqual((self.project / "brief.json").read_bytes(), raw)
        self.assertEqual(self.confirmations(), [])

    def test_brief_reports_missing_sources_and_invalid_paths_without_confirming(self) -> None:
        brief = support.sample_brief(self.project)
        brief["sources"][0]["path"] = "materials/missing.txt"
        support.write_json(self.project / "brief.json", brief)
        raw = (self.project / "brief.json").read_bytes()

        report = self.ok("brief", str(self.project))
        self.assertFalse(report["valid"])
        self.assertIn("文件不存在", "\n".join(report["missing"]))
        self.assertIn("至少一份本地原料", "\n".join(report["pending_questions"]))

        failed = self.fail("confirm", str(self.project), "--user-statement", "我确认")
        self.assertIn("文件不存在", failed.stderr)
        self.assertEqual((self.project / "brief.json").read_bytes(), raw)
        self.assertEqual(self.confirmations(), [])

    def test_confirm_requires_explicit_user_statement(self) -> None:
        support.sample_brief(self.project)
        missing = self.fail("confirm", str(self.project))
        self.assertIn("--user-statement", missing.stderr)
        self.assertIn("不得由工具猜测", missing.stderr)
        blank = self.fail("confirm", str(self.project), "--user-statement", "   ")
        self.assertIn("--user-statement", blank.stderr)
        self.assertEqual(self.confirmations(), [])

        status = self.ok("status", str(self.project))
        self.assertFalse(status["confirmation"]["exists"])
        self.assertFalse(status["can_plan"])
        self.assertFalse(status["can_render"])
        planned = self.fail("plan", str(self.project))
        self.assertIn("尚未确认", planned.stderr)
        self.assertFalse((self.project / "timeline.json").exists())

    def test_confirm_versions_are_immutable_and_ignore_later_beats(self) -> None:
        support.sample_brief(self.project, duration_s=2.0)
        statement = "按这个方案新建，确认 2 秒和先问后答方向"
        first = self.ok("confirm", str(self.project), "--user-statement", statement)
        self.assertTrue(first["recorded"])
        self.assertFalse(first["already_current"])
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["confirmation_path"], ".motionstory/confirmations/v0001.json")
        self.assertEqual(len(first["digest"]), 64)
        self.assertEqual(first["user_statement"], statement)

        record_path = self.project / ".motionstory" / "confirmations" / "v0001.json"
        record = support.read_json(record_path)
        self.assertEqual(record["version"], 1)
        self.assertEqual(record["user_statement"], statement)
        self.assertEqual(set(record["snapshot"]), {"title", "goal", "duration_s", "style", "requirements", "direction", "sources"})
        self.assertNotIn("beats", record["snapshot"])
        self.assertEqual(record["snapshot"]["sources"], [{"id": "note", "path": "materials/note.txt"}])
        self.assertIsInstance(record["confirmed_at"], str)
        self.assertNotIn(str(self.project), record_path.read_text(encoding="utf-8"))
        original_bytes = record_path.read_bytes()

        again = self.ok("confirm", str(self.project), "--user-statement", "同一方案再次确认")
        self.assertFalse(again["recorded"])
        self.assertTrue(again["already_current"])
        self.assertEqual(again["version"], 1)
        self.assertEqual(again["user_statement"], statement)
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json"])
        self.assertEqual(record_path.read_bytes(), original_bytes)

        # beats are filled after confirmation and never change the confirmed version.
        brief = support.read_json(self.project / "brief.json")
        brief["beats"] = [support.make_beat(1, layout="title")]
        support.write_json(self.project / "brief.json", brief)
        after_beats = self.ok("confirm", str(self.project), "--user-statement", "确认，beats 已填")
        self.assertTrue(after_beats["already_current"])
        self.assertEqual(after_beats["version"], 1)
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json"])
        status = self.ok("status", str(self.project))
        self.assertTrue(status["confirmation"]["matches_brief"])
        self.assertTrue(status["can_plan"])
        self.assertFalse(status["can_render"])
        self.assertTrue(any("timeline.json" in item for item in status["blocking_render"]))

        # Changing a confirmed requirement invalidates the old version.
        brief["title"] = "样例片·改"
        support.write_json(self.project / "brief.json", brief)
        stale = self.ok("status", str(self.project))
        self.assertFalse(stale["confirmation"]["matches_brief"])
        self.assertEqual(stale["confirmation"]["changed_fields"], ["title"])
        self.assertFalse(stale["can_plan"])
        self.assertFalse(stale["can_render"])
        self.assertTrue(any("确认已失效" in item and "title" in item for item in stale["blocking_plan"]))
        blocked = self.fail("plan", str(self.project))
        self.assertIn("确认已失效", blocked.stderr)
        self.assertIn("title", blocked.stderr)
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json"])

        second = self.ok("confirm", str(self.project), "--user-statement", "标题改为样例片·改，方向不变，确认")
        self.assertTrue(second["recorded"])
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["confirmation_path"], ".motionstory/confirmations/v0002.json")
        self.assertEqual(second["snapshot"]["title"], "样例片·改")
        self.assertEqual(record_path.read_bytes(), original_bytes)
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json", "v0002.json"])
        current = self.ok("status", str(self.project))
        self.assertTrue(current["confirmation"]["matches_brief"])
        self.assertEqual(current["confirmation"]["current_version"], 2)
        self.assertEqual(current["confirmation"]["history_versions"], [1, 2])

    def test_each_confirmed_field_change_requires_a_new_version(self) -> None:
        brief = support.sample_brief(self.project, duration_s=2.0)
        self.ok("confirm", str(self.project), "--user-statement", "初始确认")
        first_bytes = (self.project / ".motionstory" / "confirmations" / "v0001.json").read_bytes()
        (self.project / "materials" / "note2.txt").write_text("第二份本地原料\n", encoding="utf-8")
        (self.project / "materials" / "score.wav").write_bytes(b"local-test-audio-placeholder")

        def add_source(data: dict) -> None:
            data["sources"].append({"id": "note2", "path": "materials/note2.txt"})

        mutations = [
            ("title", lambda data: data.__setitem__("title", "新标题")),
            ("goal", lambda data: data.__setitem__("goal", "新的目标")),
            ("duration_s", lambda data: data.__setitem__("duration_s", 2.5)),
            ("style", lambda data: data.__setitem__("style", "新的风格")),
            ("requirements", lambda data: data.__setitem__("requirements", "新的要求")),
            ("direction", lambda data: data.__setitem__("direction", "新的方向")),
            ("sources", add_source),
            ("music", lambda data: data.__setitem__("music", "materials/score.wav")),
        ]
        expected_version = 1
        for field, mutate in mutations:
            with self.subTest(field=field):
                current = copy.deepcopy(brief)
                mutate(current)
                brief = current
                support.write_json(self.project / "brief.json", brief)
                status = self.ok("status", str(self.project))
                self.assertFalse(status["confirmation"]["matches_brief"])
                self.assertEqual(status["confirmation"]["changed_fields"], [field])
                self.assertFalse(status["can_plan"])
                blocked = self.fail("plan", str(self.project))
                self.assertIn("确认已失效", blocked.stderr)
                self.assertIn(field, blocked.stderr)

                expected_version += 1
                confirmed = self.ok("confirm", str(self.project), "--user-statement", f"确认修改 {field}")
                self.assertTrue(confirmed["recorded"])
                self.assertEqual(confirmed["version"], expected_version)
                if field == "duration_s":
                    self.assertEqual(confirmed["snapshot"]["duration_s"], 2.5)
                elif field == "music":
                    self.assertEqual(confirmed["snapshot"]["music"], "materials/score.wav")
                else:
                    self.assertEqual(confirmed["snapshot"][field], brief[field])
                self.assertEqual((self.project / ".motionstory" / "confirmations" / "v0001.json").read_bytes(), first_bytes)
        status = self.ok("status", str(self.project))
        self.assertTrue(status["confirmation"]["matches_brief"])
        self.assertEqual(status["confirmation"]["history_versions"], list(range(1, 10)))
        self.assertEqual(len(self.confirmations()), 9)

        # Editing only beats after the last confirmation keeps the current version.
        brief["beats"] = [support.make_beat(1)]
        support.write_json(self.project / "brief.json", brief)
        unchanged = self.ok("confirm", str(self.project), "--user-statement", "只改了 beats")
        self.assertTrue(unchanged["already_current"])
        self.assertEqual(unchanged["version"], 9)
        self.assertTrue(self.ok("status", str(self.project))["confirmation"]["matches_brief"])

    def test_invalid_brief_items_are_actionable_and_never_recorded(self) -> None:
        base = support.sample_brief(self.project)

        def pop(key: str):
            return lambda data: data.pop(key)

        cases = [
            ("title missing", pop("title"), "brief.title"),
            ("title blank", lambda d: d.__setitem__("title", "   "), "brief.title: 不能为空"),
            ("goal missing", pop("goal"), "brief.goal"),
            ("duration string", lambda d: d.__setitem__("duration_s", "2.0"), "brief.duration_s: 必须是数值秒"),
            ("duration zero", lambda d: d.__setitem__("duration_s", 0), "brief.duration_s: 必须大于 0 秒"),
            ("duration bool", lambda d: d.__setitem__("duration_s", True), "brief.duration_s: 必须是数值秒"),
            ("style missing", pop("style"), "brief.style"),
            ("requirements missing", pop("requirements"), "brief.requirements"),
            ("direction missing", pop("direction"), "brief.direction"),
            ("sources missing", pop("sources"), "brief.sources"),
            ("sources empty", lambda d: d.__setitem__("sources", []), "没有原料"),
            ("sources not array", lambda d: d.__setitem__("sources", "x"), "brief.sources: 必须是数组"),
            ("source absolute", lambda d: d["sources"][0].__setitem__("path", "/tmp/outside.txt"), "相对工程根目录"),
            ("source escapes root", lambda d: d["sources"][0].__setitem__("path", "../outside.txt"), "超出工程根目录"),
            ("source missing", lambda d: d["sources"][0].__setitem__("path", "materials/missing.txt"), "文件不存在"),
            ("source duplicate id", lambda d: d["sources"].append({"id": "note", "path": "materials/note.txt"}), "来源编号重复"),
            ("source extra field", lambda d: d["sources"][0].__setitem__("url", "x"), "未知字段"),
            ("beats not array", lambda d: d.__setitem__("beats", {}), "brief.beats: 必须是数组"),
            ("beat missing text", lambda d: d.__setitem__("beats", [support.make_beat(1, text=None)]), "brief.beats[0].text"),
            ("beat unknown source", lambda d: d.__setitem__("beats", [support.make_beat(1, source_ids=["nope"])]), "不在 sources 中"),
            ("beat show_source int", lambda d: d.__setitem__("beats", [support.make_beat(1, show_source=1)]), "show_source: 必须是布尔值"),
            ("beat weight string", lambda d: d.__setitem__("beats", [support.make_beat(1, weight="1")]), "weight: 必须是数值"),
            ("beat weight zero", lambda d: d.__setitem__("beats", [support.make_beat(1, weight=0)]), "weight: 必须大于 0"),
            ("beat unknown field", lambda d: d.__setitem__("beats", [support.make_beat(1, extra="x")]), "未知字段"),
            ("music missing file", lambda d: d.__setitem__("music", "materials/nope.wav"), "brief.music"),
            ("unknown top field", lambda d: d.__setitem__("extra", "x"), "brief.json: 未知字段"),
        ]
        for label, mutate, expected in cases:
            with self.subTest(case=label):
                brief = copy.deepcopy(base)
                mutate(brief)
                support.write_json(self.project / "brief.json", brief)
                raw = (self.project / "brief.json").read_bytes()
                report = self.ok("brief", str(self.project))
                self.assertFalse(report["valid"])
                self.assertIn(expected, "\n".join(report["missing"]))
                self.assertTrue(report["pending_questions"])
                failed = self.fail("confirm", str(self.project), "--user-statement", "我确认")
                self.assertIn(expected, failed.stderr)
                self.assertEqual((self.project / "brief.json").read_bytes(), raw)
                self.assertEqual(self.confirmations(), [])

    def test_status_reports_progress_and_missing_brief(self) -> None:
        missing = self.ok("status", str(self.project))
        self.assertFalse(missing["brief"]["exists"])
        self.assertFalse(missing["brief"]["valid"])
        self.assertTrue(missing["brief"]["issues"])
        self.assertTrue(missing["brief"]["pending_questions"])
        self.assertFalse(missing["confirmation"]["exists"])
        self.assertFalse(missing["timeline"]["exists"])
        self.assertEqual(missing["outputs"], [])
        self.assertFalse(missing["can_plan"])
        self.assertFalse(missing["can_render"])
        self.assertTrue(missing["blocking_plan"])
        self.assertTrue(missing["blocking_render"])

        absent = self.tmp / "not-created-yet"
        failed = self.fail("status", str(absent))
        self.assertIn("工程目录不存在", failed.stderr)
        self.assertFalse(absent.exists())

        support.sample_brief(self.project)
        ready = self.ok("status", str(self.project))
        self.assertTrue(ready["brief"]["valid"])
        self.assertFalse(ready["confirmation"]["exists"])
        self.assertFalse(ready["can_plan"])
        self.assertIn("尚未确认", "\n".join(ready["blocking_plan"]))

        # Invalid UTF-8 and broken JSON are explained and never rewritten.
        (self.project / "brief.json").write_bytes(b"\xff\xfe not utf8")
        broken_utf8 = (self.project / "brief.json").read_bytes()
        utf8_status = self.ok("status", str(self.project))
        self.assertFalse(utf8_status["brief"]["valid"])
        self.assertIn("UTF-8", "\n".join(utf8_status["brief"]["issues"]))
        self.assertFalse(utf8_status["can_plan"])
        self.assertTrue(utf8_status["brief"]["pending_questions"])
        failed_brief = self.fail("brief", str(self.project))
        self.assertIn("UTF-8", failed_brief.stderr)
        self.assertEqual((self.project / "brief.json").read_bytes(), broken_utf8)

        (self.project / "brief.json").write_text("{not json", encoding="utf-8")
        broken_json = (self.project / "brief.json").read_bytes()
        failed_brief = self.fail("brief", str(self.project))
        self.assertIn("JSON", failed_brief.stderr)
        self.assertEqual((self.project / "brief.json").read_bytes(), broken_json)
        json_status = self.ok("status", str(self.project))
        self.assertFalse(json_status["brief"]["valid"])
        self.assertIn("JSON", "\n".join(json_status["brief"]["issues"]))
        self.assertFalse(json_status["can_plan"])

    def test_brief_project_path_errors_are_clear(self) -> None:
        file_path = self.tmp / "not-a-directory"
        file_path.write_text("x", encoding="utf-8")
        failed = self.fail("brief", str(file_path))
        self.assertIn("不是目录", failed.stderr)
        self.assertEqual(file_path.read_text(encoding="utf-8"), "x")

        nested = self.tmp / "new-parent" / "film"
        created = self.ok("brief", str(nested))
        self.assertTrue(created["created"])
        self.assertTrue((nested / "brief.json").is_file())


if __name__ == "__main__":
    unittest.main()
