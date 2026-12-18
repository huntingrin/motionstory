"""Raster and CLI behavior tests on real frames and real MP4 output."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
import support
from fixtures.sample_projects import write_showcase

from visual.encoder import probe_media
from visual.layouts import plan_project
from visual.renderer import SceneRenderer
from visual.timeline import load_project


class RenderTests(unittest.TestCase):
    def test_motion_reveals_content_then_holds_the_settled_frame(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = load_project(write_showcase(Path(tmp) / "showcase"))
            plan = plan_project(project)[0]
            renderer = SceneRenderer(plan)
            start = np.asarray(renderer.frame_rgb(0.0), dtype=np.int16)
            middle = np.asarray(renderer.frame_rgb(plan.timing.entry_budget_s * 0.45), dtype=np.int16)
            done = np.asarray(renderer.frame_rgb(plan.timing.entry_budget_s + 0.05), dtype=np.int16)
            settled = np.asarray(renderer.frame_rgb(plan.timing.settle_s), dtype=np.int16)
            late = np.asarray(renderer.frame_rgb(plan.duration_s - 0.05), dtype=np.int16)
        self.assertEqual(start.shape, (1080, 1920, 3))
        self.assertGreater(float(np.abs(start - middle).mean()), 0.5)
        self.assertGreater(float(np.abs(done - settled).mean()), 0.01)  # secondary accent cue
        self.assertTrue(np.array_equal(settled, late))  # reading hold is pixel-stable
        for frame in (start, middle, done, settled, late):
            self.assertGreater(float(frame.std()), 8.0)
            self.assertGreater(float(frame.mean()), 8.0)
            self.assertLess(float(frame.mean()), 247.0)

    def test_image_motion_moves_whole_uncropped_panel_then_settles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = load_project(write_showcase(Path(tmp) / "showcase"))
            plan = plan_project(project)[4]  # portrait bookshop panel
            info = plan.image_info
            self.assertIsNotNone(info)
            self.assertFalse(info["cropped"])
            renderer = SceneRenderer(plan)
            early = np.asarray(renderer.frame_rgb(0.20), dtype=np.int16)
            done = np.asarray(renderer.frame_rgb(plan.timing.entry_budget_s + 0.05), dtype=np.int16)
            late = np.asarray(renderer.frame_rgb(plan.duration_s - 0.05), dtype=np.int16)
            settled = np.asarray(renderer.frame_rgb(plan.timing.settle_s), dtype=np.int16)
            texts = list(plan.all_text_layers())
        self.assertGreater(float(np.abs(early - done).mean()), 0.5)
        self.assertTrue(np.array_equal(settled, late))
        # The sharp portrait must remain inside its planned panel, with all text clear of it.
        dx0, dy0, dx1, dy1 = info["display_box"]
        px0, py0, px1, py1 = info["panel_box"]
        self.assertGreater(dx0, px0)
        self.assertGreater(dy0, py0)
        self.assertLess(dx1, px1)
        self.assertLess(dy1, py1)
        for layer in texts:
            self.assertFalse(support.box_overlap(layer.box, info["panel_box"]))

    def test_cli_renders_real_silent_h264_and_reports_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            timeline = support.make_timeline(
                [
                    support.make_shot("s1", 0.0, 1.4, title="开场标题", text="一句本地短测。", layout="title", show_source=True),
                    support.make_shot("s2", 1.4, 2.4, title="一位读者说", text="“慢一点，才看得清。”", layout="quote", show_source=False),
                ],
                duration_s=2.4,
            )
            project = support.write_material_project(root / "project", timeline)
            output = root / "out" / "sample.mp4"
            completed = support.run_visual(project, output)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            summary = json.loads(completed.stdout)
            self.assertEqual(summary["frames"], 72)
            self.assertEqual(summary["duration_s"], 2.4)
            self.assertEqual(summary["width"], 1920)
            self.assertEqual(summary["height"], 1080)
            self.assertEqual(summary["fps"], 30)
            self.assertEqual(summary["video_codec"], "h264")
            self.assertEqual(summary["pix_fmt"], "yuv420p")
            self.assertEqual(summary["audio_streams"], 0)
            self.assertTrue(output.is_file())
            self.assertGreater(output.stat().st_size, 10_000)
            # No hidden partial files remain after a successful publish.
            self.assertEqual([p.name for p in output.parent.iterdir()], ["sample.mp4"])
            probe = probe_media(output)
            streams = probe["streams"]
            self.assertEqual([item["codec_type"] for item in streams], ["video"])
            video = streams[0]
            self.assertEqual(video["codec_name"], "h264")
            self.assertEqual((video["width"], video["height"]), (1920, 1080))
            self.assertEqual(video["pix_fmt"], "yuv420p")
            self.assertEqual(video["avg_frame_rate"], "30/1")
            self.assertEqual(int(video["nb_frames"]), 72)
            self.assertAlmostEqual(float(probe["format"]["duration"]), 2.4, delta=0.02)
            # Decode every frame independently; a real MP4 must yield 72 full RGB frames.
            decoded = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:v:0", "-vf", "scale=160:90", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                capture_output=True, check=True,
            )
            self.assertEqual(len(decoded.stdout), 72 * 160 * 90 * 3)
            frames = np.frombuffer(decoded.stdout, dtype=np.uint8).reshape(72, 90, 160, 3).astype(np.float32)
            means = frames.mean(axis=(1, 2, 3))
            self.assertTrue(all(10.0 < float(value) < 245.0 for value in means))
            cut_diff = float(np.abs(frames[42] - frames[41]).mean())  # frame 42 starts shot 2 at 1.4 s
            self.assertGreater(cut_diff, 2.0)

    def test_cli_refuses_overwrite_and_leaves_existing_output_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = support.write_material_project(
                root / "project",
                support.make_timeline([support.make_shot("s1", 0.0, 1.0, title="标题", text="正文", layout="title")], duration_s=1.0),
            )
            output = root / "keep.mp4"
            output.write_bytes(b"existing-output-sentinel")
            before = hashlib.sha256(output.read_bytes()).hexdigest()
            completed = support.run_visual(project, output)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("已存在", completed.stderr)
            self.assertIn("拒绝覆盖", completed.stderr)
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(), before)
            self.assertEqual([p.name for p in root.iterdir() if "partial" in p.name], [])

    def test_cli_reports_bad_timeline_on_stderr_and_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            timeline = support.make_timeline(
                [support.make_shot("s1", 0.0, 1.0), support.make_shot("s2", 1.2, 2.0)],
                duration_s=2.0,
            )
            project = support.write_material_project(root / "project", timeline)
            output = root / "should_not_exist.mp4"
            completed = support.run_visual(project, output)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("timeline.json 校验失败", completed.stderr)
            self.assertIn("必须与上一镜 end_s 连续", completed.stderr)
            self.assertFalse(output.exists())
            self.assertEqual([p.name for p in root.iterdir() if "partial" in p.name], [])

    def test_cli_missing_project_and_missing_timeline_are_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing_project = root / "missing"
            output = root / "x.mp4"
            first = support.run_visual(missing_project, output)
            self.assertNotEqual(first.returncode, 0)
            self.assertIn("工程目录不存在", first.stderr)
            empty_project = root / "empty"
            empty_project.mkdir()
            second = support.run_visual(empty_project, output)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("timeline.json 不存在", second.stderr)
            self.assertFalse(output.exists())

    def test_cli_failure_does_not_publish_partial_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = support.write_material_project(
                root / "project",
                support.make_timeline([support.make_shot("s1", 0.0, 1.0, title="标题", text="正文")], duration_s=1.0),
            )
            # Force ffmpeg to fail by pointing PATH at a directory with no ffmpeg.
            empty_bin = root / "empty-bin"
            empty_bin.mkdir()
            bad_env = {"PATH": str(empty_bin)}
            output = root / "failed.mp4"
            completed = support.run_visual(project, output, env_extra=bad_env)
            self.assertNotEqual(completed.returncode, 0)
            self.assertIn("未找到 ffmpeg", completed.stderr)
            self.assertFalse(output.exists())
            self.assertEqual([p.name for p in root.iterdir() if "partial" in p.name], [])


if __name__ == "__main__":
    unittest.main()
