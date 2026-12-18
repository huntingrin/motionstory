"""Real CLI + real FFmpeg/ffprobe behavior tests for `render`.

The sibling director/visual/audio modules are test doubles installed only in an
isolated temp root. They produce real local H.264 MP4 and PCM WAV media so the
CLI's FFmpeg composition, probing, validation and publishing run for real.
This is not integration with the production modules.
"""

from __future__ import annotations

import copy
import json
import shutil
import unittest
from pathlib import Path

import support


def marker_calls(project: Path, name: str) -> int:
    marker = project / f".{name}-double-calls"
    if not marker.exists():
        return 0
    return len(marker.read_text(encoding="utf-8").splitlines())


def output_mp4s(project: Path) -> list[Path]:
    directory = project / "output"
    return sorted(directory.glob("*.mp4")) if directory.is_dir() else []


def staging_entries(project: Path) -> list[Path]:
    directory = project / ".motionstory" / "staging"
    return sorted(directory.iterdir()) if directory.is_dir() else []


class RenderTests(support.CliCase):
    def setUp(self) -> None:
        super().setUp()
        if not support.ffmpeg_available():
            self.skipTest("ffmpeg/ffprobe are required for render tests")

    def install_all(self) -> None:
        for name in ("director", "visual", "audio"):
            support.install_double(self.iso, name)

    def make_ready(self, duration_s: float = 2.0, beats: list | None = None) -> dict:
        if beats is None:
            beats = [
                support.make_beat(1, purpose="开场", title="问题", text="第一镜文字", layout="title", weight=1),
                support.make_beat(2, purpose="收束", title="结论", text="第二镜文字", layout="closing", weight=1),
            ]
        support.sample_brief(self.project, duration_s=duration_s, beats=beats)
        self.ok("confirm", str(self.project), "--user-statement", "确认需求与方向，允许制作")
        return self.ok("plan", str(self.project))

    def assert_valid_mp4(self, path: Path, expected_s: float) -> dict:
        self.assertTrue(path.is_file(), msg=f"missing output {path}")
        self.assertGreater(path.stat().st_size, 0)
        probe = support.ffprobe_media(path)
        streams = probe["streams"]
        video = [item for item in streams if item["codec_type"] == "video"]
        audio = [item for item in streams if item["codec_type"] == "audio"]
        self.assertEqual(len(video), 1, msg=f"expected one video stream, got {streams}")
        self.assertEqual(len(audio), 1, msg=f"expected one audio stream, got {streams}")
        self.assertEqual(video[0]["codec_name"], "h264")
        self.assertEqual(video[0]["width"], 160)
        self.assertEqual(video[0]["height"], 90)
        self.assertEqual(audio[0]["codec_name"], "aac")
        self.assertEqual(audio[0]["sample_rate"], "48000")
        self.assertEqual(audio[0]["channels"], 2)
        duration = float(probe["format"]["duration"])
        self.assertLessEqual(abs(duration - expected_s), 0.15, msg=f"duration {duration} vs {expected_s}")
        decoded = support.decode_check(path)
        self.assertEqual(decoded.returncode, 0, msg=decoded.stderr)
        return probe

    def test_render_produces_real_mp4_keeps_project_and_publishes_new_versions(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        tracked = [
            self.project / "brief.json",
            self.project / "timeline.json",
            self.project / "materials" / "note.txt",
            self.project / ".motionstory" / "confirmations" / "v0001.json",
            self.project / ".motionstory" / "plan.json",
        ]
        before = {path: path.read_bytes() for path in tracked}

        first = self.ok("render", str(self.project))
        self.assertTrue(first["rendered"])
        self.assertTrue(first["output"].startswith("output/"))
        self.assertTrue(first["output"].endswith("-v01.mp4"))
        first_path = self.project / first["output"]
        self.assertEqual(first_path.stat().st_size, first["bytes"])
        self.assertAlmostEqual(first["duration_s"], 2.0, delta=0.15)
        self.assertEqual(first["video"], {"codec": "h264", "width": 160, "height": 90})
        self.assertEqual(first["audio"], {"codec": "aac", "sample_rate": "48000", "channels": 2})
        self.assertEqual(first["shots"], 2)
        self.assertEqual(first["confirmation_version"], 1)
        self.assertEqual(first["timeline_sha256"], support.sha256_file(self.project / "timeline.json"))
        self.assertIs(first["hand_edited_timeline"], False)
        self.assert_valid_mp4(first_path, 2.0)
        self.assertEqual(marker_calls(self.project, "visual"), 1)
        self.assertEqual(marker_calls(self.project, "audio"), 1)
        self.assertEqual(staging_entries(self.project), [])
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw, msg=f"render changed project file {path}")

        first_bytes = first_path.read_bytes()
        first_hash = support.sha256_file(first_path)
        second = self.ok("render", str(self.project))
        self.assertTrue(second["rendered"])
        self.assertNotEqual(second["output"], first["output"])
        self.assertTrue(second["output"].endswith("-v02.mp4"))
        self.assertEqual(first_path.read_bytes(), first_bytes)
        self.assertEqual(support.sha256_file(first_path), first_hash)
        second_path = self.project / second["output"]
        second_bytes = second_path.read_bytes()
        self.assert_valid_mp4(second_path, 2.0)
        self.assertEqual(marker_calls(self.project, "visual"), 2)
        self.assertEqual(marker_calls(self.project, "audio"), 2)
        self.assertEqual(len(output_mp4s(self.project)), 2)
        for path, raw in before.items():
            self.assertEqual(path.read_bytes(), raw, msg=f"second render changed project file {path}")
        status = self.ok("status", str(self.project))
        self.assertEqual([item["path"] for item in status["outputs"]], [first["output"], second["output"]])

        # A hand-edited timeline with the same confirmed length is kept and rendered.
        timeline_file = self.project / "timeline.json"
        edited = support.read_json(timeline_file)
        edited["shots"][0]["end_s"] = 0.75
        edited["shots"][1]["start_s"] = 0.75
        edited["shots"][0]["text"] = "手调后的第一镜文字"
        edited["shots"][0]["layout"] = "custom-card"
        edited["shots"][1]["show_source"] = True
        support.write_json(timeline_file, edited)
        edited_raw = timeline_file.read_bytes()
        status = self.ok("status", str(self.project))
        self.assertTrue(status["timeline"]["hand_edited_since_plan"])
        self.assertTrue(status["timeline"]["valid"])
        self.assertTrue(status["timeline"]["compatible_with_brief"])
        self.assertTrue(status["timeline"]["plan_confirmation_current"])
        self.assertTrue(status["can_render"])
        self.assertEqual(status["blocking_render"], [])

        third = self.ok("render", str(self.project))
        self.assertTrue(third["hand_edited_timeline"])
        self.assertTrue(third["output"].endswith("-v03.mp4"))
        self.assertEqual(timeline_file.read_bytes(), edited_raw)
        self.assert_valid_mp4(self.project / third["output"], 2.0)
        self.assertEqual(first_path.read_bytes(), first_bytes)
        self.assertEqual(second_path.read_bytes(), second_bytes)
        self.assertEqual(edited["duration_s"], 2.0)
        self.assertEqual(len(output_mp4s(self.project)), 3)

    def test_render_rejects_old_or_mismatched_timeline_lengths_without_touching_outputs(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        first = self.ok("render", str(self.project))
        first_path = self.project / first["output"]
        first_bytes = first_path.read_bytes()
        timeline_file = self.project / "timeline.json"
        base_timeline = support.read_json(timeline_file)
        self.assertEqual(marker_calls(self.project, "visual"), 1)
        self.assertEqual(marker_calls(self.project, "audio"), 1)

        def attempt(label: str, mutate, expected: tuple[str, ...]) -> None:
            candidate = copy.deepcopy(base_timeline)
            mutate(candidate)
            support.write_json(timeline_file, candidate)
            raw = timeline_file.read_bytes()
            failed = self.fail("render", str(self.project))
            for text in expected:
                self.assertIn(text, failed.stderr)
            self.assertEqual(timeline_file.read_bytes(), raw)
            self.assertEqual(output_mp4s(self.project), [first_path])
            self.assertEqual(first_path.read_bytes(), first_bytes)
            self.assertEqual(marker_calls(self.project, "visual"), 1, msg=label)
            self.assertEqual(marker_calls(self.project, "audio"), 1, msg=label)
            self.assertEqual(staging_entries(self.project), [])

        # Duration header changed while shots still end at 2s: last shot must end at duration_s.
        attempt(
            "short shots under longer duration",
            lambda data: data.__setitem__("duration_s", 4.0),
            ("duration_s", "最后一镜"),
        )
        # A fully retimed 4s timeline cannot reuse the 2s confirmation.
        def stretch(data: dict) -> None:
            data["duration_s"] = 4.0
            data["shots"][0]["end_s"] = 2.0
            data["shots"][1]["start_s"] = 2.0
            data["shots"][1]["end_s"] = 4.0

        attempt("stretched old timeline", stretch, ("旧片长不能沿用", "duration_s"))
        # Gap and overlap are rejected; no silent trimming or padding.
        def gap(data: dict) -> None:
            data["shots"][0]["end_s"] = 0.9
            data["shots"][1]["start_s"] = 0.95

        attempt("gap between shots", gap, ("连续", "不能留空或重叠"))

        def overlap(data: dict) -> None:
            data["shots"][0]["end_s"] = 1.1
            data["shots"][1]["start_s"] = 1.0

        attempt("overlapping shots", overlap, ("连续", "不能留空或重叠"))

        def shrink_padding(data: dict) -> None:
            data["duration_s"] = 1.5
            data["shots"][1]["end_s"] = 1.5

        attempt("shorter padded timeline", shrink_padding, ("旧片长不能沿用",))
        attempt("changed title", lambda data: data.__setitem__("title", "另一个标题"), ("title", "不一致"))
        attempt("changed direction", lambda data: data.__setitem__("direction", "另一个方向"), ("direction", "不一致"))

        def repoint_source(data: dict) -> None:
            (self.project / "materials" / "other.txt").write_text("另一份本地原料\n", encoding="utf-8")
            data["sources"][0]["path"] = "materials/other.txt"

        attempt("changed source path", repoint_source, ("timeline.sources", "不一致"))
        attempt("invalid show_source", lambda data: data["shots"][0].__setitem__("show_source", "yes"), ("show_source", "布尔值"))

        # Restoring the untouched timeline recovers without losing the first output.
        timeline_file.write_bytes(json.dumps(base_timeline, ensure_ascii=False, indent=2).encode("utf-8") + b"\n")
        recovered = self.ok("render", str(self.project))
        self.assertTrue(recovered["output"].endswith("-v02.mp4"))
        self.assertEqual(first_path.read_bytes(), first_bytes)
        self.assert_valid_mp4(self.project / recovered["output"], 2.0)
        self.assertEqual(marker_calls(self.project, "visual"), 2)
        self.assertEqual(marker_calls(self.project, "audio"), 2)

    def test_stale_confirmation_and_stale_plan_binding_block_render(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        timeline_raw = (self.project / "timeline.json").read_bytes()
        plan_raw = (self.project / ".motionstory" / "plan.json").read_bytes()
        brief_file = self.project / "brief.json"

        # Requirement changed after confirmation: cannot render with old confirmation.
        goal_change = support.read_json(brief_file)
        goal_change["goal"] = "改成另一个明确目标"
        support.write_json(brief_file, goal_change)
        blocked = self.fail("render", str(self.project))
        self.assertIn("确认已失效", blocked.stderr)
        self.assertIn("goal", blocked.stderr)
        self.assertEqual(output_mp4s(self.project), [])
        self.assertEqual(marker_calls(self.project, "visual"), 0)
        self.assertEqual(marker_calls(self.project, "audio"), 0)
        self.assertEqual((self.project / "timeline.json").read_bytes(), timeline_raw)
        self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), plan_raw)

        # New confirmation exists, but timeline was planned under version 1.
        second = self.ok("confirm", str(self.project), "--user-statement", "目标改为另一个明确目标，确认")
        self.assertEqual(second["version"], 2)
        stale_plan = self.fail("render", str(self.project))
        self.assertIn("旧确认", stale_plan.stderr)
        self.assertIn("重新 plan", stale_plan.stderr)
        self.assertEqual(output_mp4s(self.project), [])
        self.assertEqual(marker_calls(self.project, "visual"), 0)
        self.assertEqual(marker_calls(self.project, "audio"), 0)
        self.assertEqual((self.project / "timeline.json").read_bytes(), timeline_raw)
        self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), plan_raw)
        self.assertEqual(staging_entries(self.project), [])

        replanned = self.ok("plan", str(self.project))
        self.assertEqual(replanned["confirmation_version"], 2)
        self.assertIsNotNone(replanned["archived_previous_timeline"])
        rendered = self.ok("render", str(self.project))
        self.assertEqual(rendered["confirmation_version"], 2)
        self.assert_valid_mp4(self.project / rendered["output"], 2.0)

    def test_new_duration_requires_new_confirmation_and_replan_then_renders_new_length(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        old = self.ok("render", str(self.project))
        old_path = self.project / old["output"]
        old_bytes = old_path.read_bytes()
        old_timeline = (self.project / "timeline.json").read_bytes()

        brief_file = self.project / "brief.json"
        changed = support.read_json(brief_file)
        changed["duration_s"] = 3.0
        support.write_json(brief_file, changed)
        blocked = self.fail("render", str(self.project))
        self.assertIn("确认已失效", blocked.stderr)
        self.assertIn("duration_s", blocked.stderr)
        self.assertEqual(marker_calls(self.project, "visual"), 1)
        self.assertEqual(marker_calls(self.project, "audio"), 1)
        self.assertEqual(output_mp4s(self.project), [old_path])
        self.assertEqual(old_path.read_bytes(), old_bytes)

        second = self.ok("confirm", str(self.project), "--user-statement", "时长改为 3 秒，确认重新制作")
        self.assertEqual(second["version"], 2)
        self.assertEqual(second["snapshot"]["duration_s"], 3.0)
        stale = self.fail("render", str(self.project))
        self.assertIn("旧片长不能沿用", stale.stderr)
        self.assertIn("duration_s", stale.stderr)
        self.assertEqual(marker_calls(self.project, "visual"), 1)
        self.assertEqual(marker_calls(self.project, "audio"), 1)
        self.assertEqual(output_mp4s(self.project), [old_path])
        self.assertEqual((self.project / "timeline.json").read_bytes(), old_timeline)

        replanned = self.ok("plan", str(self.project))
        self.assertEqual(replanned["confirmation_version"], 2)
        self.assertEqual(replanned["duration_s"], 3.0)
        archived = replanned["archived_previous_timeline"]
        self.assertIsNotNone(archived)
        self.assertEqual((self.project / archived).read_bytes(), old_timeline)

        fresh = self.ok("render", str(self.project))
        self.assertEqual(fresh["confirmation_version"], 2)
        self.assertTrue(fresh["output"].endswith("-v02.mp4"))
        self.assertAlmostEqual(fresh["duration_s"], 3.0, delta=0.15)
        probe = self.assert_valid_mp4(self.project / fresh["output"], 3.0)
        self.assertGreater(abs(float(probe["format"]["duration"]) - 2.0), 0.5)
        self.assertEqual(old_path.read_bytes(), old_bytes)
        self.assertEqual(len(output_mp4s(self.project)), 2)
        self.assertEqual(marker_calls(self.project, "visual"), 2)
        self.assertEqual(marker_calls(self.project, "audio"), 2)
        self.assertEqual([p.name for p in self.confirmations()], ["v0001.json", "v0002.json"])

    def test_missing_modules_are_reported_only_when_render_needs_them(self) -> None:
        support.install_double(self.iso, "director")
        self.make_ready(duration_s=2.0)
        timeline_raw = (self.project / "timeline.json").read_bytes()
        binding_raw = (self.project / ".motionstory" / "plan.json").read_bytes()
        # status still reads project progress without any media modules.
        status = self.ok("status", str(self.project))
        self.assertTrue(status["can_render"])

        missing_visual = self.fail("render", str(self.project))
        self.assertIn("visual 模块未就绪", missing_visual.stderr)
        self.assertEqual(output_mp4s(self.project), [])
        self.assertFalse((self.project / ".visual-double-calls").exists())
        self.assertEqual((self.project / "timeline.json").read_bytes(), timeline_raw)
        self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), binding_raw)

        support.install_double(self.iso, "visual")
        missing_audio = self.fail("render", str(self.project))
        self.assertIn("audio 模块未就绪", missing_audio.stderr)
        self.assertEqual(output_mp4s(self.project), [])
        self.assertFalse((self.project / ".visual-double-calls").exists())
        self.assertFalse((self.project / ".audio-double-calls").exists())
        self.assertEqual(staging_entries(self.project), [])
        self.assertEqual((self.project / "timeline.json").read_bytes(), timeline_raw)
        self.assertEqual((self.project / ".motionstory" / "plan.json").read_bytes(), binding_raw)

        support.install_double(self.iso, "audio")
        rendered = self.ok("render", str(self.project))
        self.assert_valid_mp4(self.project / rendered["output"], 2.0)
        self.assertEqual(output_mp4s(self.project), [self.project / rendered["output"]])

    def test_render_failures_do_not_publish_or_touch_existing_project_and_outputs(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        first = self.ok("render", str(self.project))
        first_path = self.project / first["output"]
        first_bytes = first_path.read_bytes()
        tracked = [
            self.project / "brief.json",
            self.project / "timeline.json",
            self.project / ".motionstory" / "confirmations" / "v0001.json",
            self.project / ".motionstory" / "plan.json",
        ]
        before = {path: path.read_bytes() for path in tracked}
        self.assertEqual(marker_calls(self.project, "visual"), 1)
        self.assertEqual(marker_calls(self.project, "audio"), 1)

        visual_calls = 1
        audio_calls = 1
        cases = [
            ("visual fails", {"DOUBLE_VISUAL_FAIL": "1"}, ("visual 模块执行失败", "退出码 3", "forced failure"), (1, 0)),
            ("visual no output", {"DOUBLE_VISUAL_NO_OUTPUT": "1"}, ("没有生成", "无声画面"), (1, 0)),
            ("visual wrong length", {"DOUBLE_VISUAL_DURATION": "3.4"}, ("时长", "拒绝用错长度"), (1, 0)),
            ("audio fails", {"DOUBLE_AUDIO_FAIL": "1"}, ("audio 模块执行失败", "退出码 4", "forced failure"), (1, 1)),
            ("audio no output", {"DOUBLE_AUDIO_NO_OUTPUT": "1"}, ("没有生成", "混音"), (1, 1)),
            ("audio wrong length", {"DOUBLE_AUDIO_DURATION": "1.0"}, ("时长", "拒绝用错长度"), (1, 1)),
        ]
        for label, env, expected, (visual_delta, audio_delta) in cases:
            with self.subTest(case=label):
                failed = self.fail("render", str(self.project), env=env)
                for text in expected:
                    self.assertIn(text, failed.stderr)
                visual_calls += visual_delta
                audio_calls += audio_delta
                self.assertEqual(marker_calls(self.project, "visual"), visual_calls, msg=label)
                self.assertEqual(marker_calls(self.project, "audio"), audio_calls, msg=label)
                self.assertEqual(output_mp4s(self.project), [first_path], msg=label)
                self.assertEqual(first_path.read_bytes(), first_bytes, msg=label)
                for path, raw in before.items():
                    self.assertEqual(path.read_bytes(), raw, msg=f"{label}: {path}")
                self.assertEqual(staging_entries(self.project), [], msg=label)
                status = self.ok("status", str(self.project))
                self.assertEqual(len(status["outputs"]), 1)
                self.assertEqual(status["outputs"][0]["path"], first["output"])
                self.assertTrue(status["can_render"])

        # Recovery publishes the next version and leaves the first untouched.
        recovered = self.ok("render", str(self.project))
        self.assertTrue(recovered["output"].endswith("-v02.mp4"))
        self.assertEqual(first_path.read_bytes(), first_bytes)
        self.assertEqual(len(output_mp4s(self.project)), 2)
        self.assert_valid_mp4(first_path, 2.0)
        self.assert_valid_mp4(self.project / recovered["output"], 2.0)

    def test_corrupt_or_missing_binding_and_invalid_files_leave_existing_outputs(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        first = self.ok("render", str(self.project))
        first_path = self.project / first["output"]
        first_bytes = first_path.read_bytes()
        timeline_file = self.project / "timeline.json"
        binding_file = self.project / ".motionstory" / "plan.json"
        brief_file = self.project / "brief.json"
        timeline_raw = timeline_file.read_bytes()
        binding_raw = binding_file.read_bytes()
        brief_raw = brief_file.read_bytes()
        timeline_data = json.loads(timeline_raw.decode("utf-8"))

        def expect_failure(label: str, mutate, expected: tuple[str, ...], restore) -> None:
            mutate()
            failed = self.fail("render", str(self.project))
            for text in expected:
                self.assertIn(text, failed.stderr, msg=label)
            self.assertEqual(marker_calls(self.project, "visual"), 1, msg=label)
            self.assertEqual(marker_calls(self.project, "audio"), 1, msg=label)
            self.assertEqual(output_mp4s(self.project), [first_path], msg=label)
            self.assertEqual(first_path.read_bytes(), first_bytes, msg=label)
            self.assertEqual(staging_entries(self.project), [], msg=label)
            restore()

        expect_failure(
            "corrupt plan binding",
            lambda: binding_file.write_text("{broken", encoding="utf-8"),
            ("绑定记录损坏", "重新运行 plan"),
            lambda: binding_file.write_bytes(binding_raw),
        )

        def bump_binding_version() -> None:
            record = json.loads(binding_raw.decode("utf-8"))
            record["confirmation_version"] = 99
            support.write_json(binding_file, record)

        expect_failure(
            "plan binding from other confirmation",
            bump_binding_version,
            ("旧确认", "重新 plan"),
            lambda: binding_file.write_bytes(binding_raw),
        )

        def delete_binding() -> None:
            binding_file.unlink()

        expect_failure(
            "missing plan binding",
            delete_binding,
            ("未找到 plan 绑定记录",),
            lambda: binding_file.write_bytes(binding_raw),
        )

        expect_failure(
            "invalid timeline json",
            lambda: timeline_file.write_text("{broken", encoding="utf-8"),
            ("timeline.json", "JSON"),
            lambda: timeline_file.write_bytes(timeline_raw),
        )

        def write_timeline(mutator) -> None:
            data = copy.deepcopy(timeline_data)
            mutator(data)
            support.write_json(timeline_file, data)

        expect_failure(
            "unknown source id",
            lambda: write_timeline(lambda d: d["shots"][0].__setitem__("source_ids", ["ghost"])),
            ("不在 sources 中",),
            lambda: timeline_file.write_bytes(timeline_raw),
        )
        expect_failure(
            "duplicate shot id",
            lambda: write_timeline(lambda d: d["shots"][1].__setitem__("id", d["shots"][0]["id"])),
            ("镜头编号重复",),
            lambda: timeline_file.write_bytes(timeline_raw),
        )
        expect_failure(
            "shot missing text",
            lambda: write_timeline(lambda d: d["shots"][0].pop("text")),
            ("缺少字段",),
            lambda: timeline_file.write_bytes(timeline_raw),
        )

        def change_source_path(data: dict) -> None:
            (self.project / "materials" / "other.txt").write_text("另一份本地原料\n", encoding="utf-8")
            data["sources"][0]["path"] = "materials/other.txt"

        expect_failure(
            "timeline source path differs from confirmed brief",
            lambda: write_timeline(change_source_path),
            ("timeline.sources", "不一致"),
            lambda: timeline_file.write_bytes(timeline_raw),
        )

        def break_brief_source() -> None:
            brief = json.loads(brief_raw.decode("utf-8"))
            brief["sources"][0]["path"] = "materials/gone.txt"
            support.write_json(brief_file, brief)

        expect_failure(
            "brief source missing",
            break_brief_source,
            ("brief.json 无效", "文件不存在"),
            lambda: brief_file.write_bytes(brief_raw),
        )

        # The original files and output still work after restoring them.
        self.assertEqual(timeline_file.read_bytes(), timeline_raw)
        self.assertEqual(binding_file.read_bytes(), binding_raw)
        self.assertEqual(brief_file.read_bytes(), brief_raw)
        self.assertEqual(first_path.read_bytes(), first_bytes)
        recovered = self.ok("render", str(self.project))
        self.assertTrue(recovered["output"].endswith("-v02.mp4"))
        self.assertEqual(len(output_mp4s(self.project)), 2)
        self.assert_valid_mp4(self.project / recovered["output"], 2.0)

    def test_project_relocates_and_continues_with_relative_paths_and_utf8_json(self) -> None:
        self.install_all()
        self.make_ready(duration_s=2.0)
        first = self.ok("render", str(self.project))
        first_path = self.project / first["output"]
        first_bytes = first_path.read_bytes()

        json_files = [
            self.project / "brief.json",
            self.project / "timeline.json",
            self.project / ".motionstory" / "plan.json",
            *self.confirmations(),
        ]
        project_text = str(self.project)
        for path in json_files:
            text = path.read_text(encoding="utf-8")
            support.read_json(path)
            self.assertNotIn(project_text, text, msg=f"absolute project path leaked into {path}")
        brief = support.read_json(self.project / "brief.json")
        for source in brief["sources"]:
            self.assertFalse(Path(source["path"]).is_absolute())
            self.assertTrue((self.project / source["path"]).is_file())
        self.assertIn("样例片", (self.project / "brief.json").read_text(encoding="utf-8"))

        relocated = self.tmp / "另一个助手" / "拷贝工程"
        shutil.copytree(self.project, relocated)
        status = self.ok("status", str(relocated))
        self.assertTrue(status["brief"]["valid"])
        self.assertTrue(status["confirmation"]["matches_brief"])
        self.assertEqual(status["confirmation"]["current_version"], 1)
        self.assertFalse(status["timeline"]["hand_edited_since_plan"])
        self.assertEqual([item["path"] for item in status["outputs"]], [first["output"]])

        repeated = self.ok("confirm", str(relocated), "--user-statement", "确认需求与方向，允许制作")
        self.assertTrue(repeated["already_current"])
        self.assertEqual(repeated["version"], 1)

        continued = self.ok("render", str(relocated))
        self.assertTrue(continued["output"].endswith("-v02.mp4"))
        self.assert_valid_mp4(relocated / continued["output"], 2.0)
        self.assertEqual((relocated / first["output"]).read_bytes(), first_bytes)
        self.assertEqual(len(output_mp4s(relocated)), 2)
        # The original project is untouched by work in the relocated copy.
        self.assertEqual(output_mp4s(self.project), [first_path])
        self.assertEqual(first_path.read_bytes(), first_bytes)


if __name__ == "__main__":
    unittest.main()
