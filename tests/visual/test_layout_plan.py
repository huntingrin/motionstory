"""Plan-level visual tests: attribution, copy, geometry, reading timing, images, themes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import support
from fixtures.sample_projects import FIXTURE_ASSETS, write_noir, write_showcase
from PIL import Image

from visual.errors import VisualError
from visual.layouts import plan_project, resolve_layout_name, source_credit_text
from visual.text import reading_units, visible_content
from visual.themes import select_theme
from visual.timeline import load_project, parse_timeline


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.showcase = load_project(write_showcase(root / "showcase"))
        cls.showcase_plans = plan_project(cls.showcase)
        cls.noir = load_project(write_noir(root / "noir"))
        cls.noir_plans = plan_project(cls.noir)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_show_source_controls_visible_credit_but_never_source_ids_or_copy(self) -> None:
        show_flags = []
        for plan, shot in zip(self.showcase_plans, self.showcase.shots):
            show_flags.append(shot.show_source)
            self.assertEqual(plan.source_ids, tuple(shot.source_ids))
            if shot.show_source and shot.source_ids:
                self.assertEqual(plan.credit_text, "出处 · " + " / ".join(shot.source_ids))
                credit_layers = [layer for layer in plan.layers if layer.kind == "credit"]
                self.assertEqual(len(credit_layers), 1)
                self.assertEqual("".join(layer.text or "" for layer in credit_layers), plan.credit_text)
            else:
                self.assertIsNone(plan.credit_text)
                self.assertEqual([layer for layer in plan.layers if layer.kind == "credit"], [])
            planned_copy = "".join(plan.visible_texts()).replace(" ", "")
            expected_copy = visible_content(shot.title) + visible_content(shot.text)
            self.assertEqual(planned_copy, expected_copy)
        self.assertIn(True, show_flags)
        self.assertIn(False, show_flags)

    def test_hidden_credit_keeps_quote_and_evidence_copy_in_final_plan(self) -> None:
        quote_hidden = self.showcase_plans[5]
        evidence_hidden = self.showcase_plans[6]
        self.assertEqual(quote_hidden.shot.id, "s06")
        self.assertEqual(quote_hidden.shot.layout, "quote")
        self.assertFalse(quote_hidden.shot.show_source)
        self.assertEqual(quote_hidden.source_ids, ("夜灯手记",))
        self.assertIsNone(quote_hidden.credit_text)
        self.assertIn("“原来慢下来，不是落后，", quote_hidden.visible_texts())
        self.assertIn("是把沿途的人重新看见。”", quote_hidden.visible_texts())
        self.assertFalse(any(layer.kind == "credit" for layer in quote_hidden.layers))

        self.assertEqual(evidence_hidden.shot.layout, "evidence")
        self.assertIsNone(evidence_hidden.credit_text)
        evidence_copy = "".join(evidence_hidden.visible_texts()).replace(" ", "")
        self.assertIn("三个路口，七盏灯", evidence_copy)
        self.assertIn("我记住了每一处转弯。", evidence_hidden.visible_texts())
        self.assertEqual(evidence_hidden.source_ids, ("夜灯手记",))

    def test_toggling_show_source_changes_only_credit_layer(self) -> None:
        for layout, title, text in (
            ("quote", "一位夜读的人", "“原来慢下来，是把沿途的人重新看见。”"),
            ("evidence", "17 分钟", "从地铁口走到家，过去总是低头赶路。"),
            ("closing", "今晚，换一条路回家。", "只要愿意抬头看看。"),
        ):
            plans = []
            for show in (False, True):
                timeline = support.make_timeline(
                    [support.make_shot("x", 0.0, 6.0, title=title, text=text, layout=layout, show_source=show)]
                )
                with tempfile.TemporaryDirectory() as tmp:
                    root = support.write_material_project(Path(tmp) / "p", timeline)
                    plans.append(plan_project(load_project(root))[0])
            without_credit = [(l.kind, l.text, l.x, l.y, l.image.size) for l in plans[0].layers if l.kind != "credit"]
            with_credit = [(l.kind, l.text, l.x, l.y, l.image.size) for l in plans[1].layers if l.kind != "credit"]
            self.assertEqual(without_credit, with_credit, layout)
            self.assertIsNone(plans[0].credit_text)
            self.assertTrue(plans[1].credit_text.startswith("出处 · 自制手记"))
            self.assertEqual(plans[0].source_ids, ("自制手记",))
            self.assertEqual(plans[1].source_ids, ("自制手记",))

    def test_text_inside_canvas_and_no_accidental_overlap(self) -> None:
        all_plans = [*self.showcase_plans, *self.noir_plans]
        for plan in all_plans:
            text_layers = plan.all_text_layers()
            self.assertTrue(text_layers)
            for layer in text_layers:
                x0, y0, x1, y1 = layer.box
                self.assertGreaterEqual(x0, 100, (plan.shot.id, layer.kind, layer.text))
                self.assertGreaterEqual(y0, 60, (plan.shot.id, layer.kind, layer.text))
                self.assertLessEqual(x1, 1820, (plan.shot.id, layer.kind, layer.text))
                self.assertLessEqual(y1, 1052, (plan.shot.id, layer.kind, layer.text))
            for index, first in enumerate(text_layers):
                for second in text_layers[index + 1 :]:
                    self.assertFalse(
                        support.box_overlap(first.box, second.box),
                        f"{plan.shot.id} 文本重叠：{first.text!r} 与 {second.text!r}",
                    )
            # Sharp photo frames never sit under any text in these composed layouts.
            for layer in text_layers:
                if plan.image_info is not None:
                    self.assertFalse(
                        support.box_overlap(layer.box, plan.image_info["panel_box"]),
                        f"{plan.shot.id} 文本 {layer.text!r} 压到图片框 {plan.image_info['panel_box']}",
                    )

    def test_reading_animation_finishes_early_and_holds_for_reading(self) -> None:
        for plan in self.showcase_plans:
            timing = plan.timing
            duration = plan.shot.duration_s
            self.assertLessEqual(timing.entry_budget_s, duration * 0.36 + 1e-3)
            self.assertLessEqual(timing.main_end_s, timing.entry_budget_s + 1e-3)
            main_layers = [l for l in plan.layers if l.phase == "main"]
            self.assertTrue(main_layers)
            self.assertLessEqual(max(l.end_s for l in main_layers), timing.entry_budget_s + 1e-3)
            self.assertGreaterEqual(timing.hold_s, duration * 0.64 - 1e-3)
            # The acceptance copy is sized so its post-reveal hold covers the conservative read estimate.
            self.assertGreaterEqual(timing.hold_s + 1e-3, timing.read_s, plan.shot.id)
            self.assertAlmostEqual(timing.units, reading_units(plan.shot.title + "\n" + plan.shot.text), delta=0.02)
            for layer in plan.layers:
                self.assertGreaterEqual(layer.start_s, 0.0)
                self.assertGreater(layer.dur_s, 0.0)
                self.assertLessEqual(layer.end_s, duration + 1e-3, (plan.shot.id, layer.name))
            actual_settle = max(layer.end_s for layer in plan.layers)
            self.assertAlmostEqual(timing.settle_s, actual_settle, delta=1e-3)
            if timing.secondary_start_s is not None:
                self.assertGreaterEqual(timing.secondary_start_s, timing.entry_budget_s)
                self.assertLess(timing.secondary_start_s, duration - 0.5)

    def test_short_shots_scale_entry_budget_without_late_animation(self) -> None:
        for duration in (0.8, 1.4, 2.4):
            timeline = support.make_timeline(
                [support.make_shot("a", 0.0, duration, title="短镜头", text="一句完整文案。", layout="title")],
                duration_s=duration,
            )
            with tempfile.TemporaryDirectory() as tmp:
                root = support.write_material_project(Path(tmp) / "p", timeline)
                plan = plan_project(load_project(root))[0]
            self.assertLessEqual(plan.timing.entry_budget_s, duration * 0.36 + 1e-3)
            self.assertGreaterEqual(plan.timing.hold_s, duration * 0.64 - 1e-3)
            self.assertTrue(all(layer.end_s <= duration + 1e-3 for layer in plan.layers))
            self.assertIsNone(plan.timing.secondary_start_s)

    def test_layouts_use_distinct_compositions_not_one_carousel(self) -> None:
        signature = [(plan.shot.id, plan.layout, plan.variant, plan.surface) for plan in self.showcase_plans]
        self.assertEqual(
            [(item[1], item[2]) for item in signature],
            [
                ("title", "left"),
                ("image", "stage"),
                ("quote", "margin"),
                ("evidence", "poster_accent"),
                ("image", "panel_left"),
                ("quote", "stage"),
                ("evidence", "split"),
                ("image", "panel_right"),
                ("evidence", "split_image_right"),
                ("closing", "horizon"),
            ],
        )
        self.assertEqual(len(set((p.layout, p.variant) for p in self.showcase_plans)), 10)
        self.assertEqual(len(set(p.surface for p in self.showcase_plans)), 3)
        noir_sig = [(p.layout, p.variant, p.theme.name) for p in self.noir_plans]
        self.assertEqual([item[2] for item in noir_sig], ["noir"] * 4)
        self.assertEqual(noir_sig[0][:2], ("title", "left"))
        self.assertEqual(noir_sig[3][:2], ("closing", "image_right"))

    def test_style_hint_selects_theme_and_all_palettes_render_plausibly(self) -> None:
        expectations = {
            "红白黑 编辑 杂志": "editorial",
            "深色 科技 极简 noir": "noir",
            "海雾 蓝绿 清爽": "ocean",
            "自然 森林 绿": "forest",
            "暖陶 手作 橙": "clay",
            "完全未命名的自定义方向": "editorial",
        }
        for hint, expected in expectations.items():
            self.assertEqual(select_theme(hint).name, expected, hint)
        with tempfile.TemporaryDirectory() as tmp:
            for hint, expected in expectations.items():
                root = support.write_material_project(
                    Path(tmp) / f"p_{expected}_{len(list(Path(tmp).glob('p_*')))}",
                    support.make_timeline(
                        [
                            support.make_shot("t", 0.0, 6.0, title="把一天，还给自己。", text="一份日常观察手记。", layout="title"),
                            support.make_shot("q", 6.0, 12.0, title="一位读者说", text="“慢一点，才看得清沿途的风景。”", layout="quote"),
                            support.make_shot("e", 12.0, 18.0, title="12 盏灯", text="街角亮到深夜的灯。\n自制样例记录。", layout="evidence"),
                            support.make_shot("c", 18.0, 24.0, title="今晚，换一条路回家。", text="不必走得更远，只要抬头看看。", layout="closing"),
                        ],
                        style=hint,
                    ),
                )
                project = load_project(root)
                plans = plan_project(project)
                self.assertEqual(plans[0].theme.name, expected)
                for plan in plans:
                    self.assertTrue(plan.layers)
                    for layer in plan.all_text_layers():
                        self.assertLessEqual(layer.box[2], 1820)
                        self.assertLessEqual(layer.box[3], 1052)

    def test_long_chinese_copy_shrinks_to_fit_and_never_truncates(self) -> None:
        long_title = "当一条街开始学会慢下来，城市才真正有了温度，而每个晚归的人也在重新学习怎样看见身边的人。"
        long_text = (
            "这不是一份关于速度的竞赛记录，而是一段刻意放慢的观察。"
            "我们从傍晚的窗口出发，经过摊位、书店、长椅和旧信箱，把那些平时一闪而过的细节重新读一遍，"
            "并且确认每一个字、每一个标点都仍然留在画面里，没有被裁掉，也没有压住相邻的文字。"
        )
        shots = []
        cursor = 0.0
        for index, layout in enumerate(("title", "quote", "evidence", "closing")):
            start = cursor
            end = cursor + 7.0
            shots.append(support.make_shot(f"l{index}", start, end, title=long_title, text=long_text, layout=layout))
            cursor = end
        with tempfile.TemporaryDirectory() as tmp:
            root = support.write_material_project(Path(tmp) / "long", support.make_timeline(shots))
            plans = plan_project(load_project(root))
        for plan in plans:
            planned = "".join(plan.visible_texts()).replace(" ", "")
            self.assertEqual(planned, visible_content(long_title) + visible_content(long_text), plan.layout)
            for layer in plan.all_text_layers():
                self.assertLessEqual(layer.box[2], 1820, (plan.layout, layer.kind, layer.text))
                self.assertLessEqual(layer.box[3], 1052, (plan.layout, layer.kind, layer.text))
            text_layers = plan.all_text_layers()
            for i, first in enumerate(text_layers):
                for second in text_layers[i + 1 :]:
                    self.assertFalse(support.box_overlap(first.box, second.box), (plan.layout, first.text, second.text))
            smallest = min(
                layer.image.height for layer in plan.layers if layer.kind == "text"
            )
            self.assertGreaterEqual(smallest, 18, plan.layout)

    def test_local_images_are_contained_never_cropped(self) -> None:
        image_plans = [plan for plan in [*self.showcase_plans, *self.noir_plans] if plan.image_info is not None]
        self.assertGreaterEqual(len(image_plans), 5)
        for plan in image_plans:
            info = plan.image_info
            self.assertFalse(info["cropped"], plan.shot.id)
            sw, sh = info["source_size"]
            dw, dh = info["display_size"]
            self.assertLess(abs((sw / sh) - (dw / dh)), 0.015, plan.shot.id)
            px0, py0, px1, py1 = info["panel_box"]
            dx0, dy0, dx1, dy1 = info["display_box"]
            self.assertGreaterEqual(px0, 100)
            self.assertGreaterEqual(py0, 40)
            self.assertLessEqual(px1, 1820)
            self.assertLessEqual(py1, 930)
            self.assertLessEqual(px0, dx0)
            self.assertLessEqual(py0, dy0)
            self.assertGreaterEqual(px1, dx1)
            self.assertGreaterEqual(py1, dy1)
            # The sharp display must never upscale a small source.
            self.assertLessEqual(dw, sw + 1)
            self.assertLessEqual(dh, sh + 1)
        # Wide + short picks the top-image stage; portrait and square pick side panels.
        layout_variants = {(plan.shot.id, plan.layout, plan.variant) for plan in image_plans}
        self.assertIn(("s02", "image", "stage"), layout_variants)
        self.assertIn(("s05", "image", "panel_left"), layout_variants)
        self.assertIn(("s08", "image", "panel_right"), layout_variants)
        self.assertIn(("s09", "evidence", "split_image_right"), layout_variants)

    def test_alias_and_extended_layout_name_are_rendered(self) -> None:
        self.assertEqual(resolve_layout_name("data"), "evidence")
        self.assertEqual(resolve_layout_name("photo"), "image")
        self.assertEqual(resolve_layout_name("outro"), "closing")
        self.assertEqual(resolve_layout_name("chapter-card"), "generic")
        with tempfile.TemporaryDirectory() as tmp:
            image = FIXTURE_ASSETS / "bench_square.png"
            assets = Path(tmp) / "p" / "assets"
            assets.mkdir(parents=True)
            Image.open(image).convert("RGB").save(assets / "self.png")
            timeline = support.make_timeline(
                [
                    support.make_shot("a", 0.0, 5.0, layout="data", title="5 条记录", text="别名按 evidence 渲染。"),
                    support.make_shot("b", 5.0, 10.0, layout="chapter-card", title="自定义扩展版式", text="未知布局不崩溃，使用通用陈述页。"),
                    support.make_shot("c", 10.0, 15.0, layout="photo", title="本地方图", text="图片别名按 image 渲染。", image="assets/self.png"),
                ]
            )
            root = support.write_material_project(Path(tmp) / "p", timeline)
            plans = plan_project(load_project(root))
        self.assertEqual([plan.layout for plan in plans], ["evidence", "generic", "image"])
        self.assertEqual(plans[2].variant, "panel_right")
        self.assertIsNotNone(plans[2].image_info)

    def test_source_credit_helper_never_mutates_source_ids(self) -> None:
        shot = self.showcase.shots[5]
        self.assertFalse(shot.show_source)
        self.assertIsNone(source_credit_text(shot, self.showcase))
        self.assertEqual(shot.source_ids, ("夜灯手记",))
        # No labels when source_ids is empty, even if show_source is true.
        with tempfile.TemporaryDirectory() as tmp:
            timeline = support.make_timeline([support.make_shot("x", 0.0, 5.0, source_ids=[], show_source=True)])
            root = support.write_material_project(Path(tmp) / "p", timeline)
            plan = plan_project(load_project(root))[0]
        self.assertIsNone(plan.credit_text)
        self.assertEqual(plan.source_ids, ())


if __name__ == "__main__":
    unittest.main()
