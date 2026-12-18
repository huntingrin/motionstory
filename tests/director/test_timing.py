"""Behaviour of pacing decisions visible in timeline.json."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from support import brief_payload, make_project, single_brief, timeline_problems  # noqa: E402

from director import Beat, DirectorError, beat_floor, build_timeline, load_brief  # noqa: E402
from director.timing import ceil_ms  # noqa: E402


class ProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self._counter = 0

    def project(self, brief: dict, name: str | None = None, **kwargs: object) -> Path:
        if name is None:
            self._counter += 1
            name = f"project_{self._counter}"
        return make_project(self.tmp, brief, name, **kwargs)

    def plan(self, brief: dict, **kwargs: object) -> dict:
        return build_timeline(self.project(brief, **kwargs))

    def error_text(self, brief: dict) -> str:
        with self.assertRaises(DirectorError) as caught:
            self.plan(brief)
        return "\n".join(caught.exception.issues)

    @staticmethod
    def durations(timeline: dict) -> list[float]:
        return [round(shot["end_s"] - shot["start_s"], 6) for shot in timeline["shots"]]


class ReadingAndCueFloors(ProjectCase):
    def test_longer_copy_raises_required_time(self) -> None:
        short = single_brief("quote", duration_s=3.0, text="短句。")
        long = single_brief("quote", duration_s=3.0, text="这一段证据文字明显更长，需要观众逐字读完，还要留出停顿和回看的时间。")
        self.assertEqual(timeline_problems(self.plan(short), short), [])
        message = self.error_text(long)
        self.assertIn("不足以容纳", message)
        self.assertIn("请延长 duration_s", message)
        short_floor = beat_floor(Beat(0, "p", "短句。", "", ("S1",), False, "quote", 1.0))
        long_floor = beat_floor(Beat(0, "p", "短句。", "这一段证据文字明显更长，需要观众逐字读完，还要留出停顿和回看的时间。", ("S1",), False, "quote", 1.0))
        self.assertGreater(long_floor.read_s, short_floor.read_s)

    def test_layout_purpose_shapes_holds_and_comfort(self) -> None:
        # One beat of identical copy: an image can breathe longer than a quote before it is overstretched.
        image = self.plan(single_brief("image", duration_s=15.0))
        self.assertAlmostEqual(self.durations(image)[0], 15.0)
        quote_error = self.error_text(single_brief("quote", duration_s=15.0))
        self.assertIn("超过当前分镜的舒适容量", quote_error)
        self.assertIn("补充真实内容", quote_error)

        beats = []
        for i, layout in enumerate(("title", "quote", "evidence", "image", "closing")):
            beat = {
                "purpose": "同一句话在不同版式里",
                "title": f"第{i}镜",
                "text": "看这里。",
                "source_ids": ["S1"],
                "show_source": False,
                "layout": layout,
                "weight": 1.0,
            }
            if layout == "image":
                beat["image"] = "assets/pic.svg"
            beats.append(beat)
        brief = {
            "title": "版式对照", "goal": "比较镜头目的", "duration_s": 15.0,
            "style": "素色", "requirements": "", "direction": "五个版式说同一句话",
            "sources": [{"id": "S1", "path": "raw/note.txt"}], "beats": beats,
        }
        timeline = self.plan(brief)
        by_layout = {shot["layout"]: round(shot["end_s"] - shot["start_s"], 3) for shot in timeline["shots"]}
        self.assertGreater(by_layout["image"], by_layout["title"])
        self.assertGreater(by_layout["title"], by_layout["quote"])
        self.assertLess(by_layout["evidence"], by_layout["image"])
        self.assertEqual(len(set(by_layout.values())), 5, by_layout)

    def test_narration_raises_floor(self) -> None:
        plain = single_brief("quote", duration_s=4.0, text="短句。")
        self.plan(plain)
        voiced_brief = single_brief("quote", duration_s=4.0, text="短句。", voice="assets/narration.wav")
        project = self.project(voiced_brief, voice_durations={"assets/narration.wav": 4.0})
        floor = beat_floor(load_brief(project).beats[0])
        self.assertAlmostEqual(floor.voice_s, 0.45 + 4.0 + 0.60, places=6)
        self.assertGreater(floor.total_s, 4.0)
        with self.assertRaises(DirectorError) as caught:
            build_timeline(project)
        message = "\n".join(caught.exception.issues)
        self.assertIn("不足以容纳", message)
        ok = self.plan(
            single_brief("quote", duration_s=8.0, text="短句。", voice="assets/short_narration.wav"),
            voice_durations={"assets/short_narration.wav": 1.0},
        )
        self.assertAlmostEqual(self.durations(ok)[0], 8.0)

    def test_sound_cue_adds_slot_and_breath(self) -> None:
        without = self.plan(single_brief("image", duration_s=2.5))
        self.assertAlmostEqual(self.durations(without)[0], 2.5)
        message = self.error_text(single_brief("image", duration_s=2.5, sfx="翻书声"))
        self.assertIn("不足以容纳", message)

        base = Beat(0, "p", "短标题", "一句短文案。", ("S1",), False, "image", 1.0)
        voiced = Beat(0, "p", "短标题", "一句短文案。", ("S1",), False, "image", 1.0,
                      voice="assets/voice.wav", voice_duration_s=2.0)
        both = Beat(0, "p", "短标题", "一句短文案。", ("S1",), False, "image", 1.0,
                    voice="assets/voice.wav", voice_duration_s=2.0, sfx="翻书声")
        floor_plain = beat_floor(base)
        floor_voice = beat_floor(voiced)
        floor_both = beat_floor(both)
        self.assertAlmostEqual(floor_plain.sfx_slot_s, 0.0)
        self.assertAlmostEqual(floor_voice.voice_s, 0.45 + 2.0 + 0.60, places=6)
        self.assertAlmostEqual(floor_both.sfx_slot_s, 1.2)
        self.assertAlmostEqual(floor_both.sfx_breath_s, 0.6)
        self.assertAlmostEqual(floor_both.total_s, max(floor_both.min_hold_s, floor_both.read_s, floor_both.voice_s, 1.2) + 0.6)
        self.assertAlmostEqual(floor_both.total_s - floor_voice.total_s, 0.6)


class AllocationStrategy(ProjectCase):
    def test_total_contiguous_and_exact_for_150_180_90(self) -> None:
        for topic in ("night_study", "repair_cafe"):
            for duration in (150.0, 180.0, 90.0):
                with self.subTest(topic=topic, duration=duration):
                    brief = brief_payload(topic, duration)
                    timeline = self.plan(brief)
                    self.assertEqual(timeline_problems(timeline, brief), [])
                    self.assertEqual(timeline["shots"][0]["start_s"], 0.0)
                    self.assertEqual(timeline["shots"][-1]["end_s"], duration)
                    self.assertAlmostEqual(sum(self.durations(timeline)), duration, places=5)

    def test_floors_protected_under_weight_skew(self) -> None:
        brief = brief_payload("night_study", 150.0)
        brief["beats"][3]["weight"] = 5.0
        brief["beats"][4]["weight"] = 0.4
        brief["beats"][5]["weight"] = 5.0
        project = self.project(brief)
        parsed = load_brief(project)
        timeline = build_timeline(project)
        self.assertEqual(timeline_problems(timeline, brief), [])
        for i, shot in enumerate(timeline["shots"]):
            duration = shot["end_s"] - shot["start_s"]
            floor = beat_floor(parsed.beats[i]).total_s
            self.assertGreaterEqual(duration + 1e-6, floor, f"shot {i + 1} {shot['layout']} {duration} < floor {floor}")
        # The de-emphasised image still keeps a readable dwell rather than being scaled to a sliver.
        self.assertGreater(self.durations(timeline)[4], beat_floor(parsed.beats[4]).total_s)

    def test_target_below_content_floor_is_refused_with_items(self) -> None:
        brief = brief_payload("night_study", 30.0)
        snapshot = copy.deepcopy(brief)
        message = self.error_text(brief)
        self.assertIn("duration_s=30 秒不足以容纳当前分镜", message)
        self.assertIn("阅读量与声画提示要求至少", message)
        self.assertIn("请延长 duration_s，或删减 beats、压缩文案/旁白/音效提示", message)
        self.assertIn("开场提问", message)
        self.assertEqual(brief, snapshot, "失败的分镜编排不应改动 brief")

    def test_target_above_comfort_capacity_refuses_blank_padding(self) -> None:
        for topic in ("night_study", "repair_cafe"):
            with self.subTest(topic=topic):
                message = self.error_text(brief_payload(topic, 600.0))
                self.assertIn("duration_s=600 秒超过当前分镜的舒适容量", message)
                self.assertIn("机械拉长或留下空白", message)
                self.assertIn("补充真实内容", message)
                self.assertIn("重新 plan", message)

    def test_duration_change_reflows_instead_of_uniform_scaling(self) -> None:
        d150 = self.durations(self.plan(brief_payload("night_study", 150.0)))
        d180 = self.durations(self.plan(brief_payload("night_study", 180.0)))
        d90 = self.durations(self.plan(brief_payload("night_study", 90.0)))
        self.assertEqual(len(d150), len(d180), len(d90))
        ratios_up = [b / a for a, b in zip(d150, d180)]
        ratios_down = [b / a for a, b in zip(d150, d90)]
        self.assertGreater(max(ratios_up) - min(ratios_up), 0.08, ratios_up)
        self.assertGreater(max(ratios_down) - min(ratios_down), 0.08, ratios_down)
        # A 3-minute cut expands contemplative image holds more than dense evidence text.
        def layout_share(timeline: dict) -> dict[str, float]:
            total = sum(self.durations(timeline))
            shares: dict[str, float] = {}
            for shot in timeline["shots"]:
                shares[shot["layout"]] = shares.get(shot["layout"], 0.0) + (shot["end_s"] - shot["start_s"]) / total
            return shares
        s90 = layout_share(self.plan(brief_payload("night_study", 90.0)))
        s180 = layout_share(self.plan(brief_payload("night_study", 180.0)))
        self.assertGreater(s180["image"], s90["image"] + 0.03)
        self.assertGreater(s90["evidence"], s180["evidence"] + 0.02)

    def test_exact_floor_budget_has_no_slack(self) -> None:
        brief = brief_payload("night_study", 150.0)
        project = self.project(brief)
        parsed = load_brief(project)
        floors_ms = [ceil_ms(beat_floor(beat).total_s) for beat in parsed.beats]
        target = sum(floors_ms) / 1000.0
        brief["duration_s"] = target
        timeline = build_timeline(self.project(brief))
        self.assertEqual(timeline_problems(timeline, brief), [])
        for shot, expected_ms in zip(timeline["shots"], floors_ms):
            duration_ms = round((shot["end_s"] - shot["start_s"]) * 1000.0, 3)
            self.assertAlmostEqual(duration_ms, expected_ms, places=3)

    def test_fractional_duration_keeps_exact_end(self) -> None:
        target = 97.3573
        brief = brief_payload("night_study", target)
        timeline = self.plan(brief)
        self.assertEqual(timeline["shots"][-1]["end_s"], target)
        self.assertEqual(timeline_problems(timeline, brief), [])
        self.assertAlmostEqual(sum(self.durations(timeline)), target, places=6)

    def test_weight_emphasis_changes_duration(self) -> None:
        base_brief = brief_payload("night_study", 150.0)
        hi_brief = brief_payload("night_study", 150.0)
        hi_brief["beats"][5]["weight"] = 3.0
        base = self.durations(self.plan(base_brief))
        hi = self.durations(self.plan(hi_brief))
        self.assertGreater(hi[5], base[5] + 1.0)
        self.assertAlmostEqual(sum(hi), 150.0, places=5)
        self.assertLess(sum(hi) - hi[5], sum(base) - base[5])

    def test_unknown_layout_extension_uses_default_profile(self) -> None:
        brief = single_brief("diptych", duration_s=6.0, title="双联", text="两幅画面并排。")
        timeline = self.plan(brief)
        self.assertEqual(timeline["shots"][0]["layout"], "diptych")
        self.assertEqual(timeline_problems(timeline, brief), [])
        long_error = self.error_text(single_brief("diptych", duration_s=40.0, title="双联", text="两幅画面并排。"))
        self.assertIn("超过当前分镜的舒适容量", long_error)

    def test_no_branch_by_image_number_and_no_fixed_shot_count(self) -> None:
        original = brief_payload("night_study", 150.0)
        renamed = copy.deepcopy(original)
        for i, beat in enumerate(renamed["beats"]):
            if "image" in beat:
                beat["image"] = f"assets/plate_{100 + i}.svg"
        first = self.plan(original)
        second = self.plan(renamed)
        self.assertEqual(self.durations(first), self.durations(second))
        self.assertEqual([s["id"] for s in first["shots"]], [s["id"] for s in second["shots"]])
        self.assertEqual([s["start_s"] for s in first["shots"]], [s["start_s"] for s in second["shots"]])

        for count, duration in ((3, 40.0), (11, 60.0), (14, 60.0)):
            brief = brief_payload("repair_cafe" if count == 11 else "night_study", duration)
            source_beats = brief["beats"]
            brief["beats"] = source_beats[:count]
            referenced = {sid for beat in brief["beats"] for sid in beat["source_ids"]}
            brief["sources"] = [s for s in brief["sources"] if s["id"] in referenced]
            with self.subTest(count=count):
                timeline = self.plan(brief)
                self.assertEqual(len(timeline["shots"]), count)
                self.assertEqual(timeline_problems(timeline, brief), [])

    def test_changing_topic_changes_rhythm_for_same_duration(self) -> None:
        night = self.durations(self.plan(brief_payload("night_study", 150.0)))
        repair = self.durations(self.plan(brief_payload("repair_cafe", 150.0)))
        self.assertNotEqual(len(night), len(repair))
        self.assertNotEqual(night[: min(len(night), len(repair))], repair[: min(len(night), len(repair))])


if __name__ == "__main__":
    unittest.main()
