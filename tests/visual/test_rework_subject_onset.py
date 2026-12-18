"""Focused regression: the spoken subject must already be visible at voice entry.

The sample voice clips in this project start around 0.405 s after the cut
(lead-in 0.400 to 0.410 s). Visual must not special-case any shot, filename or
voice asset: its generic entrance schedule has to show title and main image by
that point while keeping motion and a stable reading hold.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import support
from fixtures.sample_projects import FIXTURE_ASSETS

from visual.layouts import plan_project
from visual.renderer import SceneRenderer
from visual.timeline import load_project

OBSERVED_VOICE_ENTRY_S = 0.405


def _visibility(renderer: SceneRenderer, layers, region_boxes, at_s: float) -> float:
    """How much of the final ink/photo in a region is already observable at at_s.

    Compare the early frame against the final frame on pixels that differ from
    the background. Visibility 1 means early pixels equal final; 0 means the
    region is still pure background.
    """
    final = np.asarray(renderer.final_rgb(), dtype=np.float32)
    early = np.asarray(renderer.frame_rgb(at_s), dtype=np.float32)
    background = np.asarray(renderer.plan.background.convert("RGB"), dtype=np.float32)
    visible_weight = 0.0
    total_weight = 0.0
    for x0, y0, x1, y1 in region_boxes:
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(final.shape[1], int(x1)), min(final.shape[0], int(y1))
        final_crop = final[y0:y1, x0:x1]
        early_crop = early[y0:y1, x0:x1]
        bg_crop = background[y0:y1, x0:x1]
        contrast = np.abs(final_crop - bg_crop).sum(axis=2)
        mask = contrast > 24.0
        weight = float(mask.sum())
        if weight == 0:
            continue
        error_early = np.abs(early_crop - final_crop).sum(axis=2)[mask].mean()
        error_bg = np.abs(bg_crop - final_crop).sum(axis=2)[mask].mean()
        visible_weight += max(0.0, min(1.0, 1.0 - error_early / max(1.0, error_bg))) * weight
        total_weight += weight
    return visible_weight / max(1.0, total_weight)


class SubjectOnsetRegressionTests(unittest.TestCase):
    def _make_project(self, tmp: str) -> Path:
        root = Path(tmp) / "project"
        assets = root / "assets"
        assets.mkdir(parents=True)
        shutil.copyfile(FIXTURE_ASSETS / "bench_square.png", assets / "subject.png")
        timeline = support.make_timeline(
            [
                support.make_shot(
                    "s01", 0.0, 18.0,
                    title="先看主体，再看人声",
                    text=(
                        "这是一段用于检验开场主体的说明：画面先给出标题与图片，再让人声进入。"
                        "每句都应有足够的阅读时间，也要在开口时已经能看见所述的主体，"
                        "而不是只剩序号和装饰线。"
                    ),
                    layout="image",
                    image="assets/subject.png",
                )
            ],
            duration_s=18.0,
        )
        return support.write_material_project(root, timeline)

    def test_title_and_main_image_are_already_recognizable_at_voice_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = load_project(self._make_project(tmp))
            plan = plan_project(project)[0]
            self.assertEqual(plan.layout, "image")
            self.assertIsNotNone(plan.image_info)
            title_layers = [layer for layer in plan.layers if layer.kind == "text" and layer.name == "title"]
            text_layers = [layer for layer in plan.layers if layer.kind == "text"]
            image_layers = [layer for layer in plan.layers if layer.kind == "image"]
            self.assertTrue(title_layers)
            self.assertTrue(image_layers)
            renderer = SceneRenderer(plan)
            title_boxes = [layer.box for layer in title_layers]
            image_boxes = [plan.image_info["display_box"]]
            text_boxes = [layer.box for layer in text_layers]
            title_visible = _visibility(renderer, title_layers, title_boxes, OBSERVED_VOICE_ENTRY_S)
            image_visible = _visibility(renderer, image_layers, image_boxes, OBSERVED_VOICE_ENTRY_S)
            text_visible = _visibility(renderer, text_layers, text_boxes, OBSERVED_VOICE_ENTRY_S)
            self.assertGreaterEqual(title_visible, 0.85, f"开口时标题仍不够清楚：{title_visible:.3f}")
            self.assertGreaterEqual(image_visible, 0.80, f"开口时主图仍未显出：{image_visible:.3f}")
            self.assertGreaterEqual(text_visible, 0.75, f"开口时主文仍不够清楚：{text_visible:.3f}")
            # Still animated and readable: early first frame is not the final layout, and after settle it holds.
            first = np.asarray(renderer.frame_rgb(0.0), dtype=np.int16)
            settled = np.asarray(renderer.frame_rgb(plan.timing.settle_s), dtype=np.int16)
            late = np.asarray(renderer.frame_rgb(plan.duration_s - 0.05), dtype=np.int16)
            self.assertGreater(float(np.abs(first - settled).mean()), 1.0)
            self.assertTrue(np.array_equal(settled, late))
            # Primary layers all finish inside the unchanged reading-time entry budget.
            main_layers = [layer for layer in plan.layers if layer.phase == "main"]
            self.assertLessEqual(max(layer.end_s for layer in main_layers), plan.timing.entry_budget_s + 1e-3)
            self.assertGreaterEqual(plan.timing.hold_s, plan.timing.read_s)


if __name__ == "__main__":
    unittest.main()
