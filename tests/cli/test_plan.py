"""Behavior tests for `plan` using the contract-following director test double."""

from __future__ import annotations

import json
import unittest

import support


def staging_entries(project) -> list:
    directory = project / ".motionstory" / "staging"
    return sorted(directory.iterdir()) if directory.is_dir() else []


def history_entries(project) -> list:
    directory = project / ".motionstory" / "timeline-history"
    return sorted(directory.iterdir()) if directory.is_dir() else []


class PlanTests(support.CliCase):
    def install_director(self) -> None:
        support.install_double(self.iso, "director")

    def test_plan_requires_confirmation_then_reports_director_not_ready_only_on_call(self) -> None:
        support.sample_brief(self.project, duration_s=2.0, beats=[support.make_beat(1)])
        blocked = self.fail("plan", str(self.project))
        self.assertIn("尚未确认", blocked.stderr)
        self.assertFalse((self.project / "timeline.json").exists())
        self.assertFalse((self.project / ".motionstory" / "plan.json").exists())

        # brief, status and confirm still work with no sibling module present.
        self.ok("confirm", str(self.project), "--user-statement", "确认需求和方向")
        status = self.ok("status", str(self.project))
        self.assertTrue(status["can_plan"])
        self.assertFalse(status["can_render"])
        self.assertTrue(status["confirmation"]["matches_brief"])

        not_ready = self.fail("plan", str(self.project))
        self.assertIn("director 模块未就绪", not_ready.stderr)
        self.assertIn("director", not_ready.stderr)
        self.assertFalse((self.project / "timeline.json").exists())
        self.assertFalse((self.project / ".motionstory" / "plan.json").exists())
        self.assertFalse((self.project / ".director-double-calls").exists())
        self.assertEqual(staging_entries(self.project), [])
        # Nothing is lost: after confirmation the draft is intact and still confirmable.
        brief = support.read_json(self.project / "brief.json")
        self.assertEqual(brief["beats"][0]["title"], "标题1")

    def test_plan_requires_beats_with_positive_weights(self) -> None:
        self.install_director()
        brief = support.sample_brief(self.project, duration_s=2.0, beats=[])
        self.ok("confirm", str(self.project), "--user-statement", "确认空 beats 方案")
        no_beats = self.fail("plan", str(self.project))
        self.assertIn("brief.beats", no_beats.stderr)
        self.assertIn("当前为空", no_beats.stderr)
        self.assertFalse((self.project / ".director-double-calls").exists())

        brief["beats"] = [support.make_beat(1, weight=0)]
        support.write_json(self.project / "brief.json", brief)
        bad_weight = self.fail("plan", str(self.project))
        self.assertIn("weight: 必须大于 0", bad_weight.stderr)
        self.assertFalse((self.project / "timeline.json").exists())

        brief["beats"] = [support.make_beat(1, weight=1.5)]
        support.write_json(self.project / "brief.json", brief)
        # beats are not part of the confirmed snapshot, so no re-confirm is needed.
        planned = self.ok("plan", str(self.project))
        self.assertTrue(planned["planned"])
        self.assertEqual(planned["confirmation_version"], 1)
        timeline = support.read_json(self.project / "timeline.json")
        self.assertNotIn("music", timeline)
        self.assertEqual(set(timeline["shots"][0]), {
            "id", "start_s", "end_s", "purpose", "title", "text",
            "source_ids", "show_source", "layout",
        })

    def test_plan_writes_editable_timeline_and_binding(self) -> None:
        self.install_director()
        materials = self.project / "materials"
        materials.mkdir(parents=True, exist_ok=True)
        (materials / "pic.png").write_bytes(b"local-image-placeholder")
        (materials / "voice.wav").write_bytes(b"local-voice-placeholder")
        (materials / "sfx.wav").write_bytes(b"local-sfx-placeholder")
        (materials / "score.wav").write_bytes(b"local-score-placeholder")
        beats = [
            support.make_beat(1, purpose="开场", title="问题", text="先提出问题", source_ids=["note"], show_source=False, layout="title", weight=1),
            support.make_beat(
                2,
                purpose="证据",
                title="数据",
                text="再给出证据",
                source_ids=["note"],
                show_source=True,
                layout="evidence",
                weight=2,
                image="materials/pic.png",
                voice="materials/voice.wav",
                sfx="materials/sfx.wav",
            ),
            support.make_beat(3, purpose="收束", title="结论", text="最后收束", source_ids=["note"], show_source=False, layout="closing", weight=1),
        ]
        brief = support.sample_brief(self.project, duration_s=3.0, beats=beats)
        brief["music"] = "materials/score.wav"
        support.write_json(self.project / "brief.json", brief)

        confirmed = self.ok("confirm", str(self.project), "--user-statement", "确认三镜方案与配乐")
        planned = self.ok("plan", str(self.project))
        self.assertTrue(planned["planned"])
        self.assertEqual(planned["timeline_path"], "timeline.json")
        self.assertEqual(planned["confirmation_version"], 1)
        self.assertEqual(planned["confirmation_digest"], confirmed["digest"])
        self.assertEqual(planned["duration_s"], 3.0)
        self.assertEqual(planned["shots"], 3)
        self.assertIsNone(planned["archived_previous_timeline"])

        timeline_raw = (self.project / "timeline.json").read_bytes()
        timeline = json.loads(timeline_raw.decode("utf-8"))
        self.assertEqual(timeline["title"], brief["title"])
        self.assertEqual(timeline["duration_s"], 3.0)
        self.assertEqual(timeline["style"], brief["style"])
        self.assertEqual(timeline["direction"], brief["direction"])
        self.assertEqual(timeline["sources"], brief["sources"])
        self.assertEqual(timeline["music"], "materials/score.wav")
        self.assertNotIn("goal", timeline)
        self.assertNotIn("requirements", timeline)
        shots = timeline["shots"]
        self.assertEqual([shot["id"] for shot in shots], ["s01", "s02", "s03"])
        self.assertEqual([shot["layout"] for shot in shots], ["title", "evidence", "closing"])
        self.assertAlmostEqual(shots[0]["start_s"], 0.0)
        self.assertAlmostEqual(shots[0]["end_s"], 0.75, places=3)
        self.assertAlmostEqual(shots[1]["start_s"], 0.75, places=3)
        self.assertAlmostEqual(shots[1]["end_s"], 2.25, places=3)
        self.assertAlmostEqual(shots[2]["start_s"], 2.25, places=3)
        self.assertAlmostEqual(shots[2]["end_s"], 3.0, places=3)
        self.assertEqual(shots[1]["source_ids"], ["note"])
        self.assertIs(shots[1]["show_source"], True)
        self.assertIs(shots[0]["show_source"], False)
        self.assertEqual(shots[1]["image"], "materials/pic.png")
        self.assertEqual(shots[1]["voice"], "materials/voice.wav")
        self.assertEqual(shots[1]["sfx"], "materials/sfx.wav")
        self.assertNotIn("image", shots[0])

        binding = support.read_json(self.project / ".motionstory" / "plan.json")
        self.assertEqual(binding["confirmation_version"], 1)
        self.assertEqual(binding["confirmation_digest"], confirmed["digest"])
        self.assertEqual(binding["timeline_sha256"], support.sha256_file(self.project / "timeline.json"))
        self.assertIsInstance(binding["brief_beats_sha256"], str)
        self.assertIsInstance(binding["planned_at"], str)

        status = self.ok("status", str(self.project))
        self.assertTrue(status["timeline"]["valid"])
        self.assertTrue(status["timeline"]["compatible_with_brief"])
        self.assertFalse(status["timeline"]["hand_edited_since_plan"])
        self.assertTrue(status["timeline"]["plan_confirmation_current"])
        self.assertFalse(status["timeline"]["beats_changed_since_plan"])
        self.assertEqual(status["timeline"]["shots"], 3)
        self.assertEqual(status["timeline"]["duration_s"], 3.0)
        self.assertEqual(status["timeline"]["sha256"], support.sha256_file(self.project / "timeline.json"))
        self.assertTrue(status["can_render"])
        self.assertEqual(status["blocking_render"], [])

        # Re-planning archives the replaced timeline instead of deleting it.
        replanned = self.ok("plan", str(self.project))
        self.assertEqual(replanned["confirmation_version"], 1)
        archived = replanned["archived_previous_timeline"]
        self.assertIsNotNone(archived)
        self.assertTrue(archived.startswith(".motionstory/timeline-history/"))
        self.assertEqual((self.project / archived).read_bytes(), timeline_raw)
        self.assertEqual(len(history_entries(self.project)), 1)
        self.assertEqual(staging_entries(self.project), [])
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json"])

    def test_plan_failures_preserve_existing_timeline_binding_and_history(self) -> None:
        self.install_director()
        brief = support.sample_brief(self.project, duration_s=2.0, beats=[support.make_beat(1), support.make_beat(2)])
        self.ok("confirm", str(self.project), "--user-statement", "确认两镜方案")
        first = self.ok("plan", str(self.project))
        self.assertEqual(first["shots"], 2)
        timeline_raw = (self.project / "timeline.json").read_bytes()
        binding_raw = (self.project / ".motionstory" / "plan.json").read_bytes()
        self.assertEqual(history_entries(self.project), [])

        brief["beats"] = [support.make_beat(1, title="重排后的第一镜")]
        support.write_json(self.project / "brief.json", brief)

        failures = [
            ("forced exit", {"DOUBLE_DIRECTOR_FAIL": "1"}, ("退出码 7", "forced failure")),
            ("no output", {"DOUBLE_DIRECTOR_NO_OUTPUT": "1"}, ("没有生成", "时间线")),
            ("invalid json", {"DOUBLE_DIRECTOR_INVALID_JSON": "1"}, ("不是有效的 JSON",)),
            ("wrong duration", {"DOUBLE_DIRECTOR_DURATION": "5"}, ("旧片长不能沿用", "duration_s")),
            ("wrong length shot", {"DOUBLE_DIRECTOR_DURATION": "0.5"}, ("旧片长不能沿用",)),
        ]
        for label, env, expected in failures:
            with self.subTest(case=label):
                failed = self.fail("plan", str(self.project), env=env)
                for text in expected:
                    self.assertIn(text, failed.stderr)
                self.assertEqual((self.project / "timeline.json").read_bytes(), timeline_raw)
                self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), binding_raw)
                self.assertEqual(history_entries(self.project), [])
                self.assertEqual(staging_entries(self.project), [])
                status = self.ok("status", str(self.project))
                self.assertEqual(status["timeline"]["sha256"], support.sha256_file(self.project / "timeline.json"))
                self.assertTrue(status["timeline"]["plan_confirmation_current"])
                self.assertTrue(status["timeline"]["compatible_with_brief"])

        recovered = self.ok("plan", str(self.project))
        self.assertEqual(recovered["shots"], 1)
        archived = recovered["archived_previous_timeline"]
        self.assertIsNotNone(archived)
        self.assertEqual((self.project / archived).read_bytes(), timeline_raw)
        self.assertEqual(staging_entries(self.project), [])
        self.assertEqual(len(history_entries(self.project)), 1)
        self.assertFalse(self.ok("status", str(self.project))["timeline"]["beats_changed_since_plan"])

    def test_confirmation_change_blocks_old_timeline_until_replanned(self) -> None:
        self.install_director()
        brief = support.sample_brief(self.project, duration_s=2.0, beats=[support.make_beat(1), support.make_beat(2)])
        self.ok("confirm", str(self.project), "--user-statement", "确认 2 秒方案")
        first = self.ok("plan", str(self.project))
        old_timeline = (self.project / "timeline.json").read_bytes()
        old_binding = (self.project / ".motionstory" / "plan.json").read_bytes()
        self.assertEqual(first["confirmation_version"], 1)

        brief["duration_s"] = 3.0
        support.write_json(self.project / "brief.json", brief)
        stale = self.ok("status", str(self.project))
        self.assertFalse(stale["confirmation"]["matches_brief"])
        self.assertFalse(stale["timeline"]["compatible_with_brief"])
        self.assertTrue(any("duration_s" in item for item in stale["timeline"]["compatibility_issues"]))
        blocked = self.fail("plan", str(self.project))
        self.assertIn("确认已失效", blocked.stderr)
        self.assertEqual((self.project / "timeline.json").read_bytes(), old_timeline)
        self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), old_binding)

        second = self.ok("confirm", str(self.project), "--user-statement", "改为 3 秒，确认")
        self.assertEqual(second["version"], 2)
        waiting = self.ok("status", str(self.project))
        self.assertTrue(waiting["confirmation"]["matches_brief"])
        self.assertFalse(waiting["timeline"]["compatible_with_brief"])
        self.assertFalse(waiting["timeline"]["plan_confirmation_current"])
        self.assertTrue(waiting["can_plan"])
        self.assertFalse(waiting["can_render"])
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json", "v0002.json"])

        replanned = self.ok("plan", str(self.project))
        self.assertEqual(replanned["confirmation_version"], 2)
        self.assertEqual(replanned["confirmation_digest"], second["digest"])
        self.assertEqual(replanned["duration_s"], 3.0)
        self.assertEqual(replanned["archived_previous_timeline"] is not None, True)
        self.assertEqual((self.project / replanned["archived_previous_timeline"]).read_bytes(), old_timeline)
        new_timeline = support.read_json(self.project / "timeline.json")
        self.assertEqual(new_timeline["duration_s"], 3.0)
        self.assertAlmostEqual(new_timeline["shots"][-1]["end_s"], 3.0, places=3)
        final_status = self.ok("status", str(self.project))
        self.assertTrue(final_status["timeline"]["compatible_with_brief"])
        self.assertTrue(final_status["timeline"]["plan_confirmation_current"])
        self.assertTrue(final_status["can_render"])
        self.assertEqual(final_status["blocking_render"], [])


if __name__ == "__main__":
    unittest.main()
