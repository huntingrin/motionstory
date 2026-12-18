"""Pure layout planning. Each shot becomes a ScenePlan with final boxes,
source-controlled attribution, and reading-time-aware entrance cues.

No pixels are animated here. Renderer evaluates the plan by local time.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from PIL import Image

from .errors import VisualError
from .fonts import FontResolver, default_resolver
from .primitives import (
    RING_SPEC,
    free_image_layer,
    image_panel_layer,
    make_background,
    make_stage_background,
    open_image,
    quote_mark_layer,
    rounded_rect_layer,
)
from .text import FittedText, make_text_layer, measure_fit, phrase_lines, reading_units
from .themes import Theme, select_theme
from .timeline import HEIGHT, WIDTH, Project, Shot

CREDIT_Y = 1002
CONTENT_BOTTOM = 956

LAYOUT_ALIASES = {
    "cover": "title",
    "opening": "title",
    "intro": "title",
    "hero": "title",
    "citation": "quote",
    "testimonial": "quote",
    "quotation": "quote",
    "data": "evidence",
    "stat": "evidence",
    "statistic": "evidence",
    "metric": "evidence",
    "fact": "evidence",
    "chart": "evidence",
    "number": "evidence",
    "photo": "image",
    "picture": "image",
    "visual": "image",
    "figure": "image",
    "scene": "image",
    "outro": "closing",
    "ending": "closing",
    "end": "closing",
    "finale": "closing",
    "summary": "closing",
}


@dataclass
class Layer:
    image: Image.Image
    x: int
    y: int
    kind: str
    role: str
    text: str | None = None
    anim: str = "fade"
    params: dict[str, Any] = field(default_factory=dict)
    start_s: float = 0.0
    dur_s: float = 0.0
    reveal_order: int | None = None
    phase: str = "main"
    name: str = ""

    @property
    def end_s(self) -> float:
        return self.start_s + self.dur_s

    @property
    def box(self) -> tuple[int, int, int, int]:
        return (self.x, self.y, self.x + self.image.width, self.y + self.image.height)


@dataclass(frozen=True)
class TimingInfo:
    units: float
    read_s: float
    entry_budget_s: float
    main_end_s: float
    settle_s: float
    hold_s: float
    secondary_start_s: float | None


@dataclass
class ScenePlan:
    shot: Shot
    theme: Theme
    layout: str
    variant: str
    surface: str
    width: int
    height: int
    duration_s: float
    background: Image.Image
    layers: list[Layer]
    timing: TimingInfo
    credit_text: str | None
    source_ids: tuple[str, ...]
    image_info: dict[str, Any] | None
    marker_text: str | None

    def visible_texts(self, *, include_marker: bool = False) -> list[str]:
        out = []
        for layer in self.layers:
            if layer.text is None:
                continue
            if layer.kind == "text" or (include_marker and layer.kind in ("marker", "credit")):
                out.append(layer.text)
        return out

    def all_text_layers(self) -> list[Layer]:
        return [layer for layer in self.layers if layer.kind in ("text", "marker", "credit")]


@dataclass(frozen=True)
class PlacedText:
    x: int
    y: int
    width: int
    height: int
    size: int
    lines: tuple[str, ...]
    boxes: tuple[tuple[int, int, int, int], ...]

    @property
    def bottom(self) -> int:
        return self.y + self.height


def resolve_layout_name(raw: str) -> str:
    key = raw.strip().casefold()
    if key in ("title", "quote", "evidence", "image", "closing"):
        return key
    if key in LAYOUT_ALIASES:
        return LAYOUT_ALIASES[key]
    return "generic"


def source_credit_text(shot: Shot, project: Project) -> str | None:
    """Visible attribution only when the beat asks for it. Quote copy is untouched."""
    if not shot.show_source:
        return None
    labels = project.source_labels(shot)
    if not labels:
        return None
    return "出处 · " + " / ".join(labels)


def compute_timing(shot: Shot) -> TimingInfo:
    units = reading_units(shot.title + "\n" + shot.text)
    read_s = 0.4 + 0.2 * units
    desired = max(0.62 + 0.032 * units, 0.72)
    budget = min(desired, 2.6, max(0.06, shot.duration_s * 0.36))
    secondary = None
    if shot.duration_s >= 5.2:
        secondary = min(max(budget + 0.55, shot.duration_s * 0.38), shot.duration_s - 0.95)
    return TimingInfo(
        units=round(units, 2),
        read_s=round(read_s, 2),
        entry_budget_s=round(budget, 3),
        main_end_s=round(budget, 3),
        settle_s=round(budget, 3),
        hold_s=round(shot.duration_s - budget, 3),
        secondary_start_s=None if secondary is None else round(secondary, 3),
    )


def _visible_len(text: str) -> int:
    return len("".join(part.replace(" ", "") for part in phrase_lines(text)))


def looks_metric(title: str) -> bool:
    compact = title.strip()
    return len(compact) <= 12 and any(ch.isdigit() or ch in "一二三四五六七八九十百千万亿两" for ch in compact)


class SceneBuilder:
    def __init__(
        self,
        shot: Shot,
        project: Project,
        theme: Theme,
        *,
        layout: str,
        variant: str,
        surface_name: str,
        background: Image.Image,
        timing: TimingInfo,
        credit_text: str | None,
        marker_text: str | None,
        resolver: FontResolver,
    ) -> None:
        self.shot = shot
        self.project = project
        self.theme = theme
        self.layout = layout
        self.variant = variant
        self.surface_name = surface_name
        self.surface = theme.surface(surface_name)
        self.background = background
        self.timing = timing
        self.credit_text = credit_text
        self.marker_text = marker_text
        self.resolver = resolver
        self.layers: list[Layer] = []
        self._order = 0
        self.image_info: dict[str, Any] | None = None

    def _next_order(self) -> int:
        value = self._order
        self._order += 1
        return value

    def add_layer(
        self,
        image: Image.Image,
        x: int,
        y: int,
        *,
        kind: str,
        role: str,
        text: str | None = None,
        anim: str = "fade",
        params: dict[str, Any] | None = None,
        phase: str = "main",
        start_s: float | None = None,
        dur_s: float | None = None,
        name: str = "",
        reveal: bool = True,
    ) -> Layer:
        layer = Layer(
            image=image,
            x=int(x),
            y=int(y),
            kind=kind,
            role=role,
            text=text,
            anim=anim,
            params=dict(params or {}),
            phase=phase,
            reveal_order=self._next_order() if reveal and phase == "main" and start_s is None else None,
            start_s=float(start_s or 0.0),
            dur_s=float(dur_s or 0.0),
            name=name,
        )
        self.layers.append(layer)
        return layer

    def measure(
        self,
        text: str,
        *,
        role: str,
        max_width: int,
        max_height: int,
        max_size: int,
        min_size: int = 20,
        line_height: float = 1.25,
        split_display: bool = False,
        balanced: bool = False,
        clause_break: bool = False,
    ) -> FittedText:
        return measure_fit(
            self.resolver,
            text,
            role=role,
            max_width=max_width,
            max_height=max_height,
            max_size=max_size,
            min_size=min_size,
            line_height=line_height,
            split_display=split_display,
            balanced=balanced,
            clause_break=clause_break,
        )

    def add_fitted(
        self,
        fitted: FittedText,
        *,
        role: str,
        box_x: int,
        box_w: int,
        y: int,
        color: str,
        accent_color: str | None = None,
        accent_last: bool = False,
        align: str = "left",
        kind: str = "text",
        name: str = "text",
        anim: str = "rise",
        dy: int = 30,
        phase: str = "main",
        start_s: float | None = None,
        dur_s: float | None = None,
        fade: bool = True,
    ) -> PlacedText:
        font = self.resolver.get(role, fitted.size)
        boxes: list[tuple[int, int, int, int]] = []
        line_count = len(fitted.lines)
        for index, line in enumerate(fitted.lines):
            line_color = accent_color if accent_last and index == line_count - 1 and accent_color else color
            layer_img = make_text_layer(line, font, line_color)
            if align == "center":
                lx = box_x + (box_w - layer_img.width) // 2
            elif align == "right":
                lx = box_x + box_w - layer_img.width
            else:
                lx = box_x
            ly = y + index * fitted.pitch + (fitted.pitch - layer_img.height) // 2
            layer = self.add_layer(
                layer_img,
                lx,
                ly,
                kind=kind,
                role=f"{role}:{name}",
                text=line,
                anim=anim,
                params={"dy": dy, "fade": fade},
                phase=phase,
                start_s=start_s,
                dur_s=dur_s,
                name=name,
            )
            boxes.append((layer.x, layer.y, layer.x + layer_img.width, layer.y + layer_img.height))
        return PlacedText(
            x=box_x,
            y=y,
            width=box_w,
            height=fitted.height,
            size=fitted.size,
            lines=fitted.lines,
            boxes=tuple(boxes),
        )

    def add_text_block(
        self,
        text: str,
        *,
        role: str,
        max_width: int,
        y: int,
        max_height: int,
        max_size: int,
        min_size: int = 20,
        line_height: float = 1.25,
        split_display: bool = False,
        balanced: bool = False,
        clause_break: bool = False,
        color: str,
        box_x: int | None = None,
        box_w: int | None = None,
        accent_color: str | None = None,
        accent_last: bool = False,
        align: str = "left",
        kind: str = "text",
        name: str = "text",
        anim: str = "rise",
        dy: int = 30,
        phase: str = "main",
        start_s: float | None = None,
        dur_s: float | None = None,
        fade: bool = True,
    ) -> PlacedText:
        fitted = self.measure(
            text,
            role=role,
            max_width=max_width,
            max_height=max_height,
            max_size=max_size,
            min_size=min_size,
            line_height=line_height,
            split_display=split_display,
            balanced=balanced,
            clause_break=clause_break,
        )
        bx = box_x if box_x is not None else (WIDTH - max_width) // 2
        bw = box_w if box_w is not None else max_width
        return self.add_fitted(
            fitted,
            role=role,
            box_x=bx,
            box_w=bw,
            y=y,
            color=color,
            accent_color=accent_color,
            accent_last=accent_last,
            align=align,
            kind=kind,
            name=name,
            anim=anim,
            dy=dy,
            phase=phase,
            start_s=start_s,
            dur_s=dur_s,
            fade=fade,
        )

    def add_rule(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        color: str,
        *,
        radius: int | None = None,
        anim: str = "wipe",
        name: str = "rule",
        phase: str = "main",
        start_s: float | None = None,
        dur_s: float | None = None,
    ) -> Layer:
        radius = min(width, height) // 2 if radius is None else radius
        layer = rounded_rect_layer(width, height, radius, color)
        return self.add_layer(
            layer, x, y, kind="decor", role="bar", anim=anim, name=name, phase=phase,
            start_s=start_s, dur_s=dur_s,
        )

    def add_card(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        *,
        radius: int = 26,
        name: str = "card",
    ) -> Layer:
        layer = rounded_rect_layer(
            width, height, radius, self.surface.panel, outline=self.surface.panel_border, outline_width=2
        )
        return self.add_layer(layer, x, y, kind="decor", role="card", anim="fade", name=name)

    def add_marker(self, x: int, y: int, *, align: str = "left", color: str | None = None) -> None:
        if not self.marker_text:
            return
        face = self.resolver.get("numeric_bold", 25)
        layer_img = make_text_layer(self.marker_text, face, color or self.surface.muted)
        if align == "center":
            lx = x - layer_img.width // 2
        elif align == "right":
            lx = x - layer_img.width
        else:
            lx = x
        self.add_layer(
            layer_img, lx, y, kind="marker", role="numeric_bold:marker", text=self.marker_text,
            anim="fade", name="marker", params={"fade": True},
        )

    def add_credit(self) -> None:
        if not self.credit_text:
            return
        color = self.surface.muted
        max_w = 1536
        face = self.resolver.get("medium", 26)
        width = face.getlength(self.credit_text)
        if width <= max_w:
            layer = make_text_layer(self.credit_text, face, color)
            self.add_layer(layer, 144, CREDIT_Y, kind="credit", role="medium:credit", text=self.credit_text, anim="fade", name="credit", params={"fade": True})
        else:
            self.add_text_block(
                self.credit_text,
                role="medium",
                max_width=max_w,
                box_x=144,
                box_w=max_w,
                y=992,
                max_height=62,
                max_size=26,
                min_size=16,
                line_height=1.22,
                color=color,
                kind="credit",
                name="credit",
                anim="fade",
                dy=0,
            )

    def add_secondary_rule(self, x: int, y: int, width: int, height: int, color: str, *, align: str = "left", anim: str = "wipe") -> None:
        secondary_start = self.timing.secondary_start_s
        if secondary_start is None or y + height > CONTENT_BOTTOM - 4 or y < 0:
            return
        if align == "center":
            x = x - width // 2
        self.add_rule(
            x, y, width, height, color, anim=anim, name="secondary",
            phase="secondary", start_s=secondary_start, dur_s=0.62,
        )

    def add_panel_image(
        self,
        image_path: str,
        frame_x: int,
        frame_y: int,
        frame_w: int,
        frame_h: int,
        *,
        anim: str = "slide_x",
        dx: int = 0,
        dy: int = 0,
        name: str = "image",
    ) -> dict[str, Any]:
        resolved = str((self.project.root / image_path).resolve()) if not image_path.startswith("/") else image_path
        layer_img, info = image_panel_layer(resolved, frame_w, frame_h, self.surface)
        margin = int(info["shadow_margin"])
        self.add_layer(
            layer_img,
            frame_x - margin,
            frame_y - margin,
            kind="image",
            role="image:panel",
            anim=anim,
            params={"dx": dx, "dy": dy, "fade": False},
            name=name,
        )
        sx, sy, dw, dh = info["display_in_frame"]
        record = dict(info)
        record["panel_box"] = (frame_x, frame_y, frame_x + frame_w, frame_y + frame_h)
        record["display_box"] = (frame_x + sx, frame_y + sy, frame_x + sx + dw, frame_y + sy + dh)
        record["file"] = image_path
        self.image_info = record
        return record

    def add_free_image(
        self,
        image_path: str,
        region_x: int,
        region_y: int,
        region_w: int,
        region_h: int,
        *,
        anim: str = "rise",
        dy: int = 26,
        name: str = "image",
    ) -> dict[str, Any]:
        resolved = str((self.project.root / image_path).resolve()) if not image_path.startswith("/") else image_path
        layer_img, info = free_image_layer(resolved, region_w, region_h, self.surface)
        margin = int(info["shadow_margin"])
        dw, dh = info["display_size"]
        fx = region_x + (region_w - dw) // 2
        fy = region_y + (region_h - dh) // 2
        self.add_layer(
            layer_img, fx - margin, fy - margin, kind="image", role="image:stage",
            anim=anim, params={"dy": dy, "fade": True}, name=name,
        )
        record = dict(info)
        record["panel_box"] = (fx, fy, fx + dw, fy + dh)
        record["display_box"] = (fx, fy, fx + dw, fy + dh)
        record["file"] = image_path
        self.image_info = record
        return record

    def add_decor_text(self, text: str, *, role: str, size: int, color: str, alpha: int, x: int, y: int, anim: str = "fade", name: str = "decor_text") -> None:
        if text == "“":
            layer_img = quote_mark_layer(self.resolver.get(role, size), color, alpha)
        else:
            layer_img = make_text_layer(text, self.resolver.get(role, size), color)
            if alpha < 255:
                reduced = layer_img.getchannel("A").point([int(v * alpha / 255) for v in range(256)])
                layer_img.putalpha(reduced)
        self.add_layer(layer_img, x, y, kind="decor", role=f"{role}:{name}", anim=anim, params={"fade": True}, name=name)

    def finalize(self) -> ScenePlan:
        main_layers = [layer for layer in self.layers if layer.phase == "main"]
        budget = self.timing.entry_budget_s
        base_durations = {
            "fade": 0.36,
            "rise": 0.40,
            "wipe": 0.38,
            "wipe_center": 0.40,
            "wipe_v": 0.38,
            "slide_x": 0.44,
            "slide_y": 0.44,
        }
        # Keep the first visual beat inside the reading-time budget. The primary
        # subject (all copy and any local image) starts at the cut and settles
        # quickly so it is readable when a ~0.4 s narration lead-in opens.
        # Marker, rules/cards and credit ride alongside or just after instead of
        # queueing in front of the subject. All numbers remain generic.
        max_allowed = min(budget * 0.68, max(0.04, budget - 0.04))
        max_allowed = max(0.02, max_allowed)
        durations = {
            id(layer): min(base_durations.get(layer.anim, 0.40), max_allowed)
            for layer in main_layers
        }
        lead = min(0.030, budget * 0.08)
        text_layers = [layer for layer in main_layers if layer.kind == "text"]
        text_window = min(0.16, 0.04 * max(0, len(text_layers) - 1), budget * 0.12)
        text_step = text_window / (len(text_layers) - 1) if len(text_layers) > 1 else 0.0
        decor_layers = [layer for layer in main_layers if layer.kind == "decor"]
        decor_window = min(0.14, 0.04 * max(0, len(decor_layers) - 1), budget * 0.10)
        decor_step = decor_window / (len(decor_layers) - 1) if len(decor_layers) > 1 else 0.0
        decor_index = {id(layer): index for index, layer in enumerate(decor_layers)}

        starts: dict[int, float] = {}
        for index, layer in enumerate(text_layers):
            starts[id(layer)] = lead + index * text_step
        image_seen = 0
        for layer in main_layers:
            if layer.kind == "image":
                starts[id(layer)] = lead + 0.015 * image_seen
                image_seen += 1
            elif layer.kind == "marker":
                starts[id(layer)] = 0.0
            elif layer.kind == "decor":
                starts[id(layer)] = lead + decor_index[id(layer)] * decor_step
        credit_start = lead + max(text_window, decor_window) + 0.02
        credit_seen = 0
        for layer in main_layers:
            if layer.kind == "credit":
                starts[id(layer)] = credit_start + credit_seen * 0.03
                credit_seen += 1
        for layer in main_layers:
            duration = durations[id(layer)]
            start = min(max(0.0, starts.get(id(layer), lead)), max(0.0, budget - duration))
            layer.start_s = round(start, 4)
            layer.dur_s = round(duration, 4)
        main_end = max((layer.end_s for layer in main_layers), default=0.0)
        secondary_ends = [layer.end_s for layer in self.layers if layer.phase == "secondary"]
        settle = max([main_end, *secondary_ends], default=0.0)
        secondary_start = min((layer.start_s for layer in self.layers if layer.phase == "secondary"), default=None)
        timing = replace(
            self.timing,
            main_end_s=round(main_end, 3),
            settle_s=round(settle, 3),
            hold_s=round(self.shot.duration_s - main_end, 3),
            secondary_start_s=None if secondary_start is None else round(secondary_start, 3),
        )
        return ScenePlan(
            shot=self.shot,
            theme=self.theme,
            layout=self.layout,
            variant=self.variant,
            surface=self.surface_name,
            width=WIDTH,
            height=HEIGHT,
            duration_s=self.shot.duration_s,
            background=self.background,
            layers=self.layers,
            timing=timing,
            credit_text=self.credit_text,
            source_ids=tuple(self.shot.source_ids),
            image_info=self.image_info,
            marker_text=self.marker_text,
        )


def _name_var(suffix: str) -> str:
    return "text" if not suffix else f"text_{suffix}"


def _marker_text(shot: Shot, project: Project) -> str:
    width = max(2, len(str(len(project.shots))))
    return f"{shot.index + 1:0{width}d} / {len(project.shots):0{width}d}"


def _make_builder(
    shot: Shot,
    project: Project,
    theme: Theme,
    *,
    layout: str,
    variant: str,
    surface_name: str,
    background: Image.Image,
    credit_text: str | None,
    marker: bool,
    resolver: FontResolver,
) -> SceneBuilder:
    return SceneBuilder(
        shot, project, theme,
        layout=layout,
        variant=variant,
        surface_name=surface_name,
        background=background,
        timing=compute_timing(shot),
        credit_text=credit_text,
        marker_text=_marker_text(shot, project) if marker else None,
        resolver=resolver,
    )


# --------------------------------------------------------------------------- title

def build_title(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver, *, variant_override: str | None = None) -> ScenePlan:
    s = theme.paper
    if shot.image:
        return _build_title_with_image(shot, project, theme, occ, credit_text, resolver)
    short = _visible_len(shot.title) <= 18
    center = (occ % 2 == 1) and short
    variant = variant_override or ("center" if center else "left")
    if variant == "center":
        rings: tuple[RING_SPEC, ...] = (
            (960, 560, (330, 430, 545, 680), (3, 3, 3, 3), s.ring, 0.20),
            (960, 560, (430,), (4,), s.decor, 0.30),
            (30, 1070, (210, 300, 410, 530), (2, 2, 2, 2), s.ring, 0.32),
            (1880, 80, (190, 280, 390), (2, 2, 2, 2), s.ring, 0.32),
        )
    else:
        rings = (
            (1660, 140, (150, 228, 322, 432, 552), (11, 3, 3, 3, 3), s.decor, 1.0),
            (1660, 140, (228, 322, 432, 552), (3, 3, 3, 3), s.ring, 0.48),
            (60, 1090, (180, 260, 350), (2, 2, 2), s.ring, 0.30),
        )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="title", variant=variant, surface_name="paper", background=bg, credit_text=credit_text, marker=True, resolver=resolver)

    if variant == "center":
        b.add_marker(960, 116, align="center")
        box_x, box_w = 144, WIDTH - 288
        title_fit = b.measure(shot.title, role="display", max_width=1540, max_height=430, max_size=188, min_size=24, line_height=1.14, split_display=True)
        deck_max_h = min(180, 650 - title_fit.height - 30)
        deck_fit = b.measure(shot.text, role="regular", max_width=1240, max_height=max(60, deck_max_h), max_size=52, min_size=20, line_height=1.5)
        total = title_fit.height + 30 + deck_fit.height
        region_top, region_bottom = 286, 944
        block_top = region_top + max(0, (region_bottom - region_top - min(total, region_bottom - region_top)) // 2)
        block_top = min(block_top, max(region_top, region_bottom - total))
        b.add_rule(960, block_top - 44, 104, 9, s.accent, anim="wipe_center")
        title_color = s.fg
        accent = s.accent if len(title_fit.lines) >= 2 else None
        placed_title = b.add_fitted(title_fit, role="display", box_x=box_x, box_w=box_w, y=block_top, color=title_color, accent_color=accent, accent_last=accent is not None, align="center", name="title", dy=34)
        deck_y = placed_title.bottom + 30
        placed_deck = b.add_fitted(deck_fit, role="regular", box_x=box_x, box_w=box_w, y=deck_y, color=s.fg, align="center", name="deck", dy=24)
        b.add_secondary_rule(960, placed_deck.bottom + 28, 190, 6, s.accent, align="center", anim="wipe_center")
    else:
        b.add_marker(144, 116, align="left")
        region_top, region_bottom = 288, 944
        box_x, box_w = 144, 1260
        title_fit = b.measure(shot.title, role="display", max_width=box_w, max_height=470, max_size=176, min_size=24, line_height=1.15, split_display=True)
        deck_max_h = max(60, min(180, region_bottom - region_top - title_fit.height - 30))
        deck_fit = b.measure(shot.text, role="regular", max_width=1140, max_height=deck_max_h, max_size=54, min_size=20, line_height=1.5)
        total = title_fit.height + 30 + deck_fit.height
        block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
        if total > region_bottom - region_top:
            block_top = region_top
        b.add_rule(144, block_top - 42, 124, 10, s.accent)
        accent = s.accent if len(title_fit.lines) >= 2 else None
        placed_title = b.add_fitted(title_fit, role="display", box_x=box_x, box_w=box_w, y=block_top, color=s.fg, accent_color=accent, accent_last=accent is not None, name="title", dy=36)
        placed_deck = b.add_fitted(deck_fit, role="regular", box_x=150, box_w=box_w, y=placed_title.bottom + 30, color=s.fg, name="deck", dy=24)
        b.add_secondary_rule(150, placed_deck.bottom + 28, 220, 6, s.accent)
    b.add_credit()
    return b.finalize()


def _build_title_with_image(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.paper
    variant = "split_image"
    rings: tuple[RING_SPEC, ...] = (
        (34, 1080, (170, 250, 345), (2, 2, 2), s.ring, 0.30),
        (1860, 46, (130, 205, 300), (2, 2, 2), s.ring, 0.34),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="title", variant=variant, surface_name="paper", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 118, align="left")
    col_x, col_w = 144, 758
    title_fit = b.measure(shot.title, role="display", max_width=col_w, max_height=430, max_size=136, min_size=24, line_height=1.15, split_display=True)
    deck_max_h = max(60, min(210, 870 - title_fit.height - 32))
    deck_fit = b.measure(shot.text, role="regular", max_width=col_w - 10, max_height=deck_max_h, max_size=42, min_size=20, line_height=1.52)
    total = title_fit.height + 32 + deck_fit.height
    region_top, region_bottom = 196, 944
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    b.add_rule(144, block_top - 42, 112, 9, s.accent)
    accent = s.accent if len(title_fit.lines) >= 2 else None
    pt = b.add_fitted(title_fit, role="display", box_x=col_x, box_w=col_w, y=block_top, color=s.fg, accent_color=accent, accent_last=accent is not None, name="title", dy=34)
    pd = b.add_fitted(deck_fit, role="regular", box_x=col_x + 4, box_w=col_w - 6, y=pt.bottom + 32, color=s.fg, name="deck", dy=24)
    b.add_secondary_rule(col_x + 4, pd.bottom + 26, 180, 6, s.accent)
    b.add_panel_image(shot.image or "", 1000, 138, 792, 790, anim="slide_x", dx=62)
    b.add_credit()
    return b.finalize()


# --------------------------------------------------------------------------- quote

def build_quote(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    if shot.image:
        return _build_quote_with_image(shot, project, theme, occ, credit_text, resolver)
    if occ % 2 == 0:
        return _build_quote_margin(shot, project, theme, credit_text, resolver)
    return _build_quote_stage(shot, project, theme, credit_text, resolver)


def _build_quote_margin(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.paper
    variant = "margin"
    rings: tuple[RING_SPEC, ...] = (
        (1870, 110, (150, 230, 325, 430), (2, 2, 2, 2), s.ring, 0.36),
        (30, 1080, (170, 250, 345), (2, 2, 2), s.ring, 0.30),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="quote", variant=variant, surface_name="paper", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 112, align="left")
    b.add_decor_text("“", role="serif_bold", size=200, color=s.accent, alpha=255, x=126, y=150, anim="rise", name="quote_mark")
    head_fit = b.measure(shot.title, role="bold", max_width=1370, max_height=140, max_size=48, min_size=24, line_height=1.35)
    head_y = 170
    ph = b.add_fitted(head_fit, role="bold", box_x=300, box_w=1370, y=head_y, color=s.accent, name="heading", dy=22)
    rule_y = ph.bottom + 18
    b.add_rule(300, rule_y, 88, 6, s.accent)
    body_role = theme.quote_role if theme.serif_quotes else "bold"
    body_top_min = rule_y + 58
    body_fit = b.measure(shot.text, role=body_role, max_width=1480, max_height=max(160, 932 - body_top_min), max_size=112, min_size=22, line_height=1.38, balanced=True, clause_break=True)
    region_h = 932 - body_top_min
    body_y = body_top_min + max(0, int((region_h - body_fit.height) * 0.45))
    body_y = min(body_y, max(body_top_min, 932 - body_fit.height))
    body_accent = s.accent if len(body_fit.lines) >= 2 else None
    pb = b.add_fitted(body_fit, role=body_role, box_x=180, box_w=1480, y=body_y, color=s.fg, accent_color=body_accent, accent_last=body_accent is not None, name="quote", dy=32)
    b.add_secondary_rule(180, pb.bottom + 28, 170, 6, s.accent)
    b.add_credit()
    return b.finalize()


def _build_quote_stage(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.deep
    variant = "stage"
    rings: tuple[RING_SPEC, ...] = (
        (1830, 110, (140, 220, 320, 440), (3, 3, 3, 3), s.ring, 0.34),
        (40, 1040, (180, 265, 365, 480), (3, 3, 3, 3), s.ring, 0.30),
        (1840, 112, (220,), (5,), s.decor, 0.52),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="quote", variant=variant, surface_name="deep", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 112, align="left")
    b.add_decor_text("“", role="serif_bold", size=230, color=s.decor, alpha=110, x=1622, y=120, anim="fade", name="quote_mark")
    head_fit = b.measure(shot.title, role="bold", max_width=1320, max_height=140, max_size=48, min_size=24, line_height=1.35)
    ph = b.add_fitted(head_fit, role="bold", box_x=144, box_w=1320, y=172, color=s.accent, name="heading", dy=22)
    rule_y = ph.bottom + 20
    b.add_rule(144, rule_y, 74, 6, s.decor)
    body_role = theme.quote_role if theme.serif_quotes else "bold"
    body_top_min = rule_y + 48
    body_fit = b.measure(shot.text, role=body_role, max_width=1420, max_height=max(160, 920 - body_top_min), max_size=118, min_size=22, line_height=1.34, balanced=True, clause_break=True)
    region_h = 920 - body_top_min
    body_y = body_top_min + max(0, int((region_h - body_fit.height) * 0.36))
    body_y = min(body_y, max(body_top_min, 920 - body_fit.height))
    body_accent = s.accent if len(body_fit.lines) >= 2 else None
    pb = b.add_fitted(body_fit, role=body_role, box_x=144, box_w=1480, y=body_y, color=s.fg, accent_color=body_accent, accent_last=body_accent is not None, name="quote", dy=34)
    b.add_secondary_rule(144, pb.bottom + 28, 190, 6, s.decor)
    b.add_credit()
    return b.finalize()


def _build_quote_with_image(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.paper if occ % 2 == 0 else theme.deep
    image_left = occ % 2 == 1
    variant = "split_image_left" if image_left else "split_image_right"
    rings: tuple[RING_SPEC, ...] = (
        (30, 1080, (170, 250, 345), (2, 2, 2), s.ring, 0.28),
        (1870, 50, (130, 210, 310), (2, 2, 2), s.ring, 0.30),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="quote", variant=variant, surface_name=s.name, background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    frame_x = 144 if image_left else 1004
    col_x = 1040 if image_left else 144
    col_w = 736
    b.add_marker(col_x, 116, align="left")
    head_fit = b.measure(shot.title, role="bold", max_width=col_w, max_height=140, max_size=44, min_size=24, line_height=1.36)
    ph = b.add_fitted(head_fit, role="bold", box_x=col_x, box_w=col_w, y=172, color=s.accent, name="heading", dy=22)
    rule_y = ph.bottom + 20
    b.add_rule(col_x, rule_y, 72, 6, s.decor)
    body_role = theme.quote_role if theme.serif_quotes else "bold"
    body_top_min = rule_y + 44
    body_fit = b.measure(shot.text, role=body_role, max_width=col_w, max_height=max(150, 926 - body_top_min), max_size=82, min_size=22, line_height=1.38, balanced=True, clause_break=True)
    region_h = 926 - body_top_min
    body_y = body_top_min + max(0, int((region_h - body_fit.height) * 0.30))
    body_y = min(body_y, max(body_top_min, 926 - body_fit.height))
    body_accent = s.accent if len(body_fit.lines) >= 2 else None
    pb = b.add_fitted(body_fit, role=body_role, box_x=col_x, box_w=col_w, y=body_y, color=s.fg, accent_color=body_accent, accent_last=body_accent is not None, name="quote", dy=32)
    b.add_secondary_rule(col_x, pb.bottom + 26, 170, 6, s.decor)
    b.add_panel_image(shot.image or "", frame_x, 140, 772, 786, anim="slide_x", dx=-60 if image_left else 60)
    b.add_credit()
    return b.finalize()


# --------------------------------------------------------------------------- evidence

def build_evidence(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    if shot.image:
        return _build_evidence_with_image(shot, project, theme, occ, credit_text, resolver)
    if occ == 0:
        return _build_evidence_poster(shot, project, theme, credit_text, resolver, surface=theme.accent, variant="poster_accent")
    if occ == 2:
        return _build_evidence_poster(shot, project, theme, credit_text, resolver, surface=theme.deep, variant="poster_deep")
    return _build_evidence_split(shot, project, theme, credit_text, resolver)


def _build_evidence_poster(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver, *, surface, variant: str) -> ScenePlan:
    s = surface
    if s == theme.accent:
        rings: tuple[RING_SPEC, ...] = (
            (30, 1040, (220, 320, 440, 580), (3, 3, 3, 3), s.ring, 0.44),
            (1890, 70, (180, 280, 400, 530), (3, 3, 3, 3), s.ring, 0.40),
            (30, 1040, (280,), (6,), s.decor, 0.30),
        )
    else:
        rings = (
            (30, 1040, (220, 320, 440, 580), (3, 3, 3, 3), s.ring, 0.34),
            (1890, 70, (180, 280, 400, 530), (3, 3, 3, 3), s.ring, 0.32),
            (1890, 70, (280,), (6,), s.decor, 0.56),
        )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="evidence", variant=variant, surface_name=s.name, background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 112, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=1500, max_height=395, max_size=236, min_size=24, line_height=1.08, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=1260, max_height=230, max_size=52, min_size=20, line_height=1.52)
    gap = 34
    total = title_fit.height + gap + text_fit.height
    region_top, region_bottom = 278, 938
    block_top = region_top + max(0, (region_bottom - region_top - min(total, region_bottom - region_top)) // 2)
    block_top = min(block_top, max(region_top, region_bottom - total))
    b.add_rule(960, block_top - 44, 112, 9, s.decor, anim="wipe_center")
    title_color = s.fg if variant == "poster_accent" else s.accent
    pt = b.add_fitted(title_fit, role="display", box_x=144, box_w=WIDTH - 288, y=block_top, color=title_color, align="center", name="headline", dy=34)
    pd = b.add_fitted(text_fit, role="regular", box_x=144, box_w=WIDTH - 288, y=pt.bottom + gap, color=s.fg, align="center", name="evidence", dy=24)
    b.add_secondary_rule(960, pd.bottom + 26, 190, 6, s.decor, align="center", anim="wipe_center")
    b.add_credit()
    return b.finalize()


def _build_evidence_split(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.paper
    variant = "split"
    rings: tuple[RING_SPEC, ...] = (
        (1880, 70, (150, 230, 335, 455), (2, 2, 2, 2), s.ring, 0.30),
        (40, 1090, (180, 260, 360), (2, 2, 2), s.ring, 0.26),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="evidence", variant=variant, surface_name="paper", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 112, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=960, max_height=520, max_size=190, min_size=24, line_height=1.12, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=524, max_height=420, max_size=42, min_size=20, line_height=1.55)
    center_y = 582
    title_y = max(276, center_y - title_fit.height // 2)
    title_y = min(title_y, max(276, CONTENT_BOTTOM - title_fit.height))
    card_w = 588
    card_x = 1188
    pad_x, pad_y = 36, 30
    card_h = text_fit.height + pad_y * 2
    card_y = max(238, center_y - card_h // 2)
    card_y = min(card_y, max(238, CONTENT_BOTTOM - card_h))
    b.add_rule(144, title_y - 40, 96, 8, s.accent)
    metric = looks_metric(shot.title)
    accent_last = s.accent if (len(title_fit.lines) >= 2 and not metric) else None
    title_color = s.accent if metric else s.fg
    pt = b.add_fitted(title_fit, role="display", box_x=144, box_w=980, y=title_y, color=title_color, accent_color=accent_last, accent_last=accent_last is not None, name="headline", dy=34)
    b.add_secondary_rule(144, pt.bottom + 26, 170, 6, s.accent)
    b.add_card(card_x, card_y, card_w, card_h, radius=26, name="evidence_card")
    b.add_rule(card_x + pad_x, card_y + 22, 46, 5, s.accent, name="card_rule")
    b.add_fitted(text_fit, role="regular", box_x=card_x + pad_x, box_w=524, y=card_y + pad_y + 8, color=s.fg, name="evidence", dy=22)
    b.add_credit()
    return b.finalize()


def _build_evidence_with_image(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.paper if occ % 2 == 0 else theme.deep
    image_right = occ % 2 == 0
    variant = "split_image_right" if image_right else "split_image_left"
    rings: tuple[RING_SPEC, ...] = (
        (48, 1070, (160, 240, 335), (2, 2, 2), s.ring, 0.28),
        (1870, 50, (130, 210, 310), (2, 2, 2), s.ring, 0.28),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="evidence", variant=variant, surface_name=s.name, background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    frame_x = 1004 if image_right else 144
    col_x = 144 if image_right else 1036
    col_w = 740
    b.add_marker(col_x, 114, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=col_w, max_height=350, max_size=120, min_size=24, line_height=1.12, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=col_w - 8, max_height=280, max_size=42, min_size=20, line_height=1.55)
    total = title_fit.height + 28 + text_fit.height
    region_top, region_bottom = 236, 942
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    b.add_rule(col_x, block_top - 42, 92, 8, s.accent)
    metric = looks_metric(shot.title)
    accent_last = s.accent if (len(title_fit.lines) >= 2 and not metric) else None
    title_color = s.accent if metric else s.fg
    pt = b.add_fitted(title_fit, role="display", box_x=col_x, box_w=col_w, y=block_top, color=title_color, accent_color=accent_last, accent_last=accent_last is not None, name="headline", dy=34)
    pd = b.add_fitted(text_fit, role="regular", box_x=col_x, box_w=col_w - 6, y=pt.bottom + 28, color=s.fg, name="evidence", dy=24)
    b.add_secondary_rule(col_x, pd.bottom + 26, 170, 6, s.accent)
    b.add_panel_image(shot.image or "", frame_x, 144, 772, 780, anim="slide_x", dx=60 if image_right else -60)
    b.add_credit()
    return b.finalize()


# --------------------------------------------------------------------------- image

def build_image(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    if not shot.image:
        raise ValueError("image layout requires image")
    image_path = str((project.root / shot.image).resolve())
    image = open_image(image_path)
    sw, sh = image.size
    wide = sw / max(1, sh) >= 1.38
    units = reading_units(shot.title + "\n" + shot.text)
    title_plain = shot.title.replace("\n", "").replace("|", "")
    text_plain = shot.text.replace("\n", "").replace("|", "")
    stage_ok = (
        wide
        and occ % 2 == 0
        and units <= 23
        and len(title_plain) <= 18
        and len(text_plain) <= 34
    )
    if stage_ok:
        return _build_image_stage(shot, project, theme, credit_text, resolver, image_path)
    return _build_image_panel(shot, project, theme, occ, credit_text, resolver, image_path, sw, sh)


def _build_image_stage(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver, image_path: str) -> ScenePlan:
    s = theme.deep
    variant = "stage"
    bg = make_stage_background(image_path, s)
    b = _make_builder(shot, project, theme, layout="image", variant=variant, surface_name="deep", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    # Sharp hero image sits in its own region above the caption band: no text overlap, no crop.
    info = b.add_free_image(image_path, 144, 46, 1632, 724, anim="rise", dy=26, name="photo")
    b.add_marker(1776, CREDIT_Y, align="right")
    rule_y = 796
    b.add_rule(144, rule_y, 76, 6, s.decor)
    title_fit = b.measure(shot.title, role="bold", max_width=1632, max_height=84, max_size=62, min_size=22, line_height=1.18)
    pt = b.add_fitted(title_fit, role="bold", box_x=144, box_w=1632, y=824, color=s.fg, name="title", dy=22)
    text_y = min(pt.bottom + 2, 934)
    text_fit = b.measure(shot.text, role="regular", max_width=1632, max_height=max(30, 966 - text_y), max_size=40, min_size=20, line_height=1.32)
    b.add_fitted(text_fit, role="regular", box_x=144, box_w=1632, y=text_y, color=s.fg, name="caption", dy=18)
    b.add_credit()
    return b.finalize()


def _build_image_panel(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver, image_path: str, sw: int, sh: int) -> ScenePlan:
    s = theme.paper if occ % 2 == 0 else theme.deep
    image_left = occ % 2 == 1
    variant = "panel_left" if image_left else "panel_right"
    rings: tuple[RING_SPEC, ...] = (
        (24, 1080, (170, 250, 345), (2, 2, 2), s.ring, 0.27),
        (1880, 40, (130, 210, 310), (2, 2, 2), s.ring, 0.30),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="image", variant=variant, surface_name=s.name, background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    frame_x = 144 if image_left else 940
    frame_w, frame_h, frame_y = 836, 770, 136
    col_x = 1036 if image_left else 144
    col_w = 740
    b.add_marker(col_x, 116, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=col_w, max_height=340, max_size=98, min_size=24, line_height=1.15, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=col_w - 6, max_height=280, max_size=42, min_size=20, line_height=1.55)
    total = title_fit.height + 28 + text_fit.height
    region_top, region_bottom = 238, 944
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    block_top = min(block_top, max(region_top, region_bottom - total))
    b.add_rule(col_x, block_top - 42, 88, 8, s.accent)
    accent_last = s.accent if len(title_fit.lines) >= 2 else None
    pt = b.add_fitted(title_fit, role="display", box_x=col_x, box_w=col_w, y=block_top, color=s.fg, accent_color=accent_last, accent_last=accent_last is not None, name="title", dy=34)
    pd = b.add_fitted(text_fit, role="regular", box_x=col_x, box_w=col_w - 6, y=pt.bottom + 28, color=s.fg, name="caption", dy=24)
    b.add_secondary_rule(col_x, pd.bottom + 26, 170, 6, s.accent)
    b.add_panel_image(image_path, frame_x, frame_y, frame_w, frame_h, anim="slide_x", dx=-60 if image_left else 60, name="photo")
    b.add_credit()
    return b.finalize()


# --------------------------------------------------------------------------- closing

def build_closing(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    if shot.image:
        return _build_closing_with_image(shot, project, theme, occ, credit_text, resolver)
    variant = "horizon" if occ % 2 == 0 else "resolve"
    if variant == "horizon":
        return _build_closing_horizon(shot, project, theme, credit_text, resolver)
    return _build_closing_resolve(shot, project, theme, credit_text, resolver)


def _build_closing_horizon(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.deep
    rings: tuple[RING_SPEC, ...] = (
        (960, 560, (380, 500, 640, 790), (3, 3, 2, 2), s.ring, 0.18),
        (960, 560, (380,), (4,), s.ring, 0.30),
        (40, 1090, (180, 260, 360), (2, 2, 2), s.ring, 0.26),
        (1890, 60, (150, 230, 330), (2, 2, 2), s.ring, 0.26),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="closing", variant="horizon", surface_name="deep", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(960, 116, align="center")
    title_fit = b.measure(shot.title, role="display", max_width=1520, max_height=430, max_size=168, min_size=24, line_height=1.16, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=1220, max_height=200, max_size=48, min_size=20, line_height=1.55)
    total = title_fit.height + 30 + text_fit.height
    region_top, region_bottom = 286, 940
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    block_top = min(block_top, max(region_top, region_bottom - total))
    b.add_rule(960, block_top - 46, 112, 10, s.accent, anim="wipe_center")
    accent = s.accent if len(title_fit.lines) >= 2 else None
    pt = b.add_fitted(title_fit, role="display", box_x=144, box_w=WIDTH - 288, y=block_top, color=s.fg, accent_color=accent, accent_last=accent is not None, align="center", name="statement", dy=36)
    pd = b.add_fitted(text_fit, role="regular", box_x=144, box_w=WIDTH - 288, y=pt.bottom + 30, color=s.fg, align="center", name="closing_note", dy=24)
    b.add_secondary_rule(960, pd.bottom + 28, 190, 6, s.decor, align="center", anim="wipe_center")
    b.add_credit()
    return b.finalize()


def _build_closing_resolve(shot: Shot, project: Project, theme: Theme, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.deep
    rings: tuple[RING_SPEC, ...] = (
        (1720, 100, (160, 240, 340, 460), (3, 3, 3, 3), s.ring, 0.32),
        (1720, 100, (240,), (6,), s.decor, 0.50),
        (50, 1080, (170, 250, 350), (2, 2, 2), s.ring, 0.26),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="closing", variant="resolve", surface_name="deep", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    b.add_marker(144, 112, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=1300, max_height=430, max_size=146, min_size=24, line_height=1.14, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=1080, max_height=230, max_size=46, min_size=20, line_height=1.52)
    total = title_fit.height + 30 + text_fit.height
    region_top, region_bottom = 276, 942
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    block_top = min(block_top, max(region_top, region_bottom - total))
    bar_h = max(180, min(total, 520))
    b.add_rule(144, block_top + 2, 8, bar_h, s.accent, anim="wipe_v")
    accent = s.accent if len(title_fit.lines) >= 2 else None
    pt = b.add_fitted(title_fit, role="display", box_x=196, box_w=1300, y=block_top, color=s.fg, accent_color=accent, accent_last=accent is not None, name="statement", dy=36)
    pd = b.add_fitted(text_fit, role="regular", box_x=200, box_w=1080, y=pt.bottom + 30, color=s.fg, name="closing_note", dy=24)
    b.add_secondary_rule(200, pd.bottom + 28, 180, 6, s.decor)
    b.add_credit()
    return b.finalize()


def _build_closing_with_image(shot: Shot, project: Project, theme: Theme, occ: int, credit_text: str | None, resolver: FontResolver) -> ScenePlan:
    s = theme.deep
    image_right = occ % 2 == 0
    variant = "image_right" if image_right else "image_left"
    rings: tuple[RING_SPEC, ...] = (
        (36, 1080, (170, 250, 350), (2, 2, 2), s.ring, 0.28),
        (1870, 50, (140, 220, 320), (2, 2, 2), s.ring, 0.28),
    )
    bg = make_background(s, WIDTH, HEIGHT, rings)
    b = _make_builder(shot, project, theme, layout="closing", variant=variant, surface_name="deep", background=bg, credit_text=credit_text, marker=True, resolver=resolver)
    frame_x = 1004 if image_right else 144
    col_x = 144 if image_right else 1010
    col_w = 748
    b.add_marker(col_x, 116, align="left")
    title_fit = b.measure(shot.title, role="display", max_width=col_w, max_height=390, max_size=112, min_size=24, line_height=1.15, split_display=True)
    text_fit = b.measure(shot.text, role="regular", max_width=col_w - 8, max_height=240, max_size=42, min_size=20, line_height=1.52)
    total = title_fit.height + 28 + text_fit.height
    region_top, region_bottom = 228, 940
    block_top = region_top + max(0, (region_bottom - region_top - total) // 2)
    block_top = min(block_top, max(region_top, region_bottom - total))
    b.add_rule(col_x, block_top - 44, 96, 9, s.accent)
    accent = s.accent if len(title_fit.lines) >= 2 else None
    pt = b.add_fitted(title_fit, role="display", box_x=col_x, box_w=col_w, y=block_top, color=s.fg, accent_color=accent, accent_last=accent is not None, name="statement", dy=36)
    pd = b.add_fitted(text_fit, role="regular", box_x=col_x, box_w=col_w - 6, y=pt.bottom + 28, color=s.fg, name="closing_note", dy=24)
    b.add_secondary_rule(col_x, pd.bottom + 26, 180, 6, s.decor)
    b.add_panel_image(shot.image or "", frame_x, 146, 772, 772, anim="slide_x", dx=60 if image_right else -60)
    b.add_credit()
    return b.finalize()


def plan_project(project: Project, resolver: FontResolver | None = None) -> list[ScenePlan]:
    faces = resolver or default_resolver()
    theme = select_theme(project.style, project.direction)
    counts: dict[str, int] = {}
    plans: list[ScenePlan] = []
    for shot in project.shots:
        layout = resolve_layout_name(shot.layout)
        occ = counts.get(layout, 0)
        counts[layout] = occ + 1
        credit_text = source_credit_text(shot, project)
        if layout == "title":
            plan = build_title(shot, project, theme, occ, credit_text, faces)
        elif layout == "quote":
            plan = build_quote(shot, project, theme, occ, credit_text, faces)
        elif layout == "evidence":
            plan = build_evidence(shot, project, theme, occ, credit_text, faces)
        elif layout == "image":
            if not shot.image:
                raise VisualError(f"镜头 {shot.id!r} 使用 image 版式但没有 image 字段")
            plan = build_image(shot, project, theme, occ, credit_text, faces)
        elif layout == "closing":
            plan = build_closing(shot, project, theme, occ, credit_text, faces)
        else:
            plan = build_title(shot, project, theme, occ, credit_text, faces, variant_override="center")
            plan.layout = "generic"
        plans.append(plan)
    return plans
