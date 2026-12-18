"""Timeline boundary tests: visual reads the shared contract, never invents state."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401  (adds tests/visual to sys.path)
from fixtures.sample_projects import write_showcase

from visual.errors import VisualError
from visual.timeline import FPS, frame_spans, load_project, parse_timeline


class TimelineTests(unittest.TestCase):
    def test_showcase_loads_and_maps_every_frame_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = load_project(write_showcase(Path(tmp) / "showcase"))
        self.assertEqual(len(project.shots), 10)
        self.assertAlmostEqual(project.duration_s, 71.8, places=3)
        spans = frame_spans(project)
        self.assertEqual(sum(item.frame_count for item in spans), round(project.duration_s * FPS))
        self.assertEqual(spans[0].start_frame, 0)
        for previous, current in zip(spans, spans[1:]):
            self.assertEqual(previous.end_frame, current.start_frame)
        self.assertEqual(spans[-1].end_frame, round(project.duration_s * FPS))
        self.assertEqual([item.shot_index for item in spans], list(range(10)))

    def test_missing_timeline_has_correctable_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(VisualError) as ctx:
                load_project(tmp)
        self.assertIn("timeline.json", str(ctx.exception))

    def test_malformed_json_reports_location(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "timeline.json").write_text('{"title": "坏"', encoding="utf-8")
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        self.assertIn("不是有效的 JSON", str(ctx.exception))

    def test_non_finite_number_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "timeline.json").write_text('{"title": "x", "duration_s": NaN, "shots": []}', encoding="utf-8")
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        self.assertIn("无效数值", str(ctx.exception))

    def test_gap_overlap_and_uncovered_tail_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = support.write_material_project(
                Path(tmp) / "p",
                support.make_timeline(
                    [
                        support.make_shot("a", 0.0, 1.0),
                        support.make_shot("b", 1.2, 2.0),
                    ],
                    duration_s=2.5,
                ),
            )
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        text = str(ctx.exception)
        self.assertIn("必须与上一镜 end_s 连续", text)
        self.assertIn("最后一镜必须结束于 duration_s", text)

    def test_missing_fields_are_all_collected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            timeline = support.make_timeline([support.make_shot("a", 0.0, 1.0)])
            del timeline["style"]
            del timeline["shots"][0]["title"]
            timeline["shots"][0]["show_source"] = "yes"
            with self.assertRaises(VisualError) as ctx:
                parse_timeline(root, timeline)
        text = str(ctx.exception)
        self.assertIn("timeline.style", text)
        self.assertIn("title: 缺少字段", text)
        self.assertIn("show_source: 必须是布尔值", text)

    def test_source_file_escape_and_missing_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "materials").mkdir()
            timeline = support.make_timeline(
                [support.make_shot("a", 0.0, 1.0)],
                sources=[
                    {"id": "逃逸", "path": "../outside.txt"},
                    {"id": "绝对", "path": "/etc/hosts"},
                    {"id": "缺失", "path": "materials/nope.txt"},
                ],
            )
            with self.assertRaises(VisualError) as ctx:
                parse_timeline(root, timeline)
        text = str(ctx.exception)
        self.assertIn("超出工程根目录", text)
        self.assertIn("不能使用绝对路径", text)
        self.assertIn("文件不存在", text)

    def test_missing_local_image_and_unknown_source_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = support.write_material_project(
                Path(tmp) / "p",
                support.make_timeline(
                    [
                        support.make_shot("a", 0.0, 1.0, layout="image", image="assets/none.png", source_ids=["没有这个来源"])
                    ]
                ),
            )
            # Timeline references a source id that is not in sources, so fix source_ids to isolate image issue.
            data = json.loads((root / "timeline.json").read_text(encoding="utf-8"))
            data["shots"][0]["source_ids"] = ["自制手记"]
            (root / "timeline.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        self.assertIn("文件不存在", str(ctx.exception))
        self.assertIn("assets/none.png", str(ctx.exception))

        with tempfile.TemporaryDirectory() as tmp:
            root = support.write_material_project(
                Path(tmp) / "p",
                support.make_timeline([support.make_shot("a", 0.0, 1.0, source_ids=["幽灵来源"])]),
            )
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        self.assertIn("不在 sources 中", str(ctx.exception))

    def test_image_layout_without_image_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = support.write_material_project(
                Path(tmp) / "p",
                support.make_timeline([support.make_shot("a", 0.0, 1.0, layout="image")]),
            )
            with self.assertRaises(VisualError) as ctx:
                load_project(root)
        self.assertIn("layout 为 image 时必须提供本地图片", str(ctx.exception))

    def test_too_short_shot_for_one_frame_has_actionable_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = support.write_material_project(
                Path(tmp) / "p",
                support.make_timeline(
                    [support.make_shot("a", 0.0, 0.01), support.make_shot("b", 0.01, 1.0)],
                    duration_s=1.0,
                ),
            )
            with self.assertRaises(VisualError) as ctx:
                frame_spans(load_project(project))
        self.assertIn("不足 1 帧", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
