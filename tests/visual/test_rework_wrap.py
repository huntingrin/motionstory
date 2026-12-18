"""Focused regression for Chinese line breaking in quote shots.

The copy and geometry are self-made equivalents of the production failure:
long attributions with a comma before the final short clause, and a quotation
whose closing punctuation cluster is wider than the remaining space.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import support
from fixtures.sample_projects import FIXTURE_ASSETS

from visual.fonts import default_resolver
from visual.layouts import plan_project
from visual.text import (
    CLOSING_PUNCT,
    OPENING_PUNCT,
    visible_content,
    wrap_paragraph,
    wrap_paragraph_clauses,
)
from visual.timeline import load_project


def _non_space(text: str) -> str:
    return "".join(text.split())


class WrapRegressionTests(unittest.TestCase):
    def _assert_clean_wrap(self, source: str, lines: list[str], font, max_width: float) -> None:
        self.assertGreaterEqual(len(lines), 2)
        self.assertEqual(_non_space("".join(lines)), _non_space(source), "断行不得吞字或增字")
        for index, line in enumerate(lines):
            self.assertTrue(line.strip(), f"出现空行：{lines}")
            stripped = line.strip()
            self.assertNotIn(stripped[0], CLOSING_PUNCT, f"第 {index + 1} 行以句末或闭引号开头：{lines}")
            self.assertNotIn(stripped[-1], OPENING_PUNCT, f"第 {index + 1} 行以开引号结尾：{lines}")
            has_base = any(ch not in CLOSING_PUNCT and not ch.isspace() for ch in stripped)
            self.assertTrue(has_base, f"第 {index + 1} 行是孤立的闭引号或标点：{lines}")
        for index, line in enumerate(lines):
            self.assertLessEqual(
                font.getlength(line), max_width + 1e-6, f"第 {index + 1} 行越出列宽：{lines}"
            )

    def test_long_attribution_never_starts_a_line_with_comma(self) -> None:
        source = "——东门里旧书驿站值班摘记（模拟），第 2 周"
        face = default_resolver().get("serif_bold", 82)
        lines = wrap_paragraph_clauses(source, face, 736)
        self._assert_clean_wrap(source, lines, face, 736)

    def test_quotation_never_orphans_closing_quote_or_full_stop(self) -> None:
        source = "“新书上架的那排，问的人明显多了。”"
        face = default_resolver().get("bold", 44)
        lines = wrap_paragraph(source, face, 736)
        self._assert_clean_wrap(source, lines, face, 736)

    def test_planned_quote_layers_stay_inside_text_column_without_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            assets = root / "assets"
            assets.mkdir(parents=True)
            shutil.copyfile(FIXTURE_ASSETS / "bench_square.png", assets / "self.png")
            shots = [
                support.make_shot(
                    "q1", 0.0, 9.0,
                    title="“新书上架的那排，问的人明显多了。”",
                    text="——东门里旧书驿站值班摘记（模拟），第 2 周",
                    layout="quote", image="assets/self.png",
                ),
                support.make_shot(
                    "q2", 9.0, 18.0,
                    title="“把问题问对，答案才会出现。”",
                    text="——城南服务点值班摘记（模拟），第 3 周",
                    layout="quote", image="assets/self.png",
                ),
            ]
            timeline = support.make_timeline(shots, duration_s=18.0)
            project_dir = support.write_material_project(root, timeline)
            project = load_project(project_dir)
            plans = plan_project(project)
        for plan, shot in zip(plans, project.shots):
            planned = "".join(plan.visible_texts()).replace(" ", "")
            self.assertEqual(planned, visible_content(shot.title) + visible_content(shot.text), plan.shot.id)
            text_layers = [layer for layer in plan.layers if layer.kind == "text"]
            self.assertTrue(text_layers)
            for layer in text_layers:
                text = (layer.text or "").strip()
                self.assertNotIn(text[0], CLOSING_PUNCT, f"{plan.shot.id} 行首标点：{layer.text!r}")
                self.assertTrue(any(ch not in CLOSING_PUNCT and not ch.isspace() for ch in text), f"{plan.shot.id} 孤立闭引号：{layer.text!r}")
                # Quote-with-image columns are 736 px wide. A line layer has 2 px padding each side.
                self.assertLessEqual(layer.image.width, 736 + 4, f"{plan.shot.id} 文本层越过列宽：{layer.text!r}")
                self.assertGreaterEqual(layer.image.height, 24, f"{plan.shot.id} 字号过小不可读：{layer.text!r}")
                box = layer.box
                self.assertGreaterEqual(box[0], 100)
                self.assertGreaterEqual(box[1], 60)
                self.assertLessEqual(box[2], 1820)
                self.assertLessEqual(box[3], 1052)
            # The main serif attribution keeps a readable display size, not a tiny fallback.
            body_heights = [layer.image.height for layer in text_layers if layer.role.startswith("serif_bold")]
            self.assertTrue(body_heights, f"{plan.shot.id} 缺少正文层")
            self.assertGreaterEqual(max(body_heights), 60, f"{plan.shot.id} 正文字号被压到不可读")


if __name__ == "__main__":
    unittest.main()
