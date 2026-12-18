"""Evaluate ScenePlans by local time and compose RGBA layers on 1920x1080."""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from .layouts import Layer, ScenePlan, plan_project
from .primitives import apply_opacity, ease_out_cubic
from .timeline import FPS, FrameSpan, Project, frame_spans


def _blit(canvas: Image.Image, source: Image.Image, x: int, y: int) -> None:
    """Alpha-composite a layer at signed coordinates, clipping against the canvas."""
    cw, ch = canvas.size
    sw, sh = source.size
    left = max(0, x)
    top = max(0, y)
    right = min(cw, x + sw)
    bottom = min(ch, y + sh)
    if right <= left or bottom <= top:
        return
    sx = left - x
    sy = top - y
    w = right - left
    h = bottom - top
    if sx == 0 and sy == 0 and w == sw and h == sh:
        canvas.alpha_composite(source, dest=(left, top))
    else:
        canvas.alpha_composite(source.crop((sx, sy, sx + w, sy + h)), dest=(left, top))


def _evaluate_layer(layer: Layer, t: float) -> tuple[Image.Image, int, int] | None:
    if t < layer.start_s - 1e-9:
        return None
    duration = layer.dur_s
    u = 1.0 if duration <= 0 else (t - layer.start_s) / duration
    if u >= 1.0:
        return layer.image, layer.x, layer.y
    if u <= 0.0:
        return None
    e = ease_out_cubic(u)
    anim = layer.anim
    params = layer.params
    if anim in ("rise", "fade_rise"):
        alpha = e if params.get("fade", True) else 1.0
        dy = int(params.get("dy", 30))
        image = apply_opacity(layer.image, alpha) if alpha < 0.999 else layer.image
        return image, layer.x, layer.y + int(round((1.0 - e) * dy))
    if anim == "fade":
        alpha = e if params.get("fade", True) else 1.0
        image = apply_opacity(layer.image, alpha) if alpha < 0.999 else layer.image
        return image, layer.x, layer.y
    if anim == "slide_x":
        dx = int(params.get("dx", 48))
        alpha = e if params.get("fade", False) else 1.0
        image = apply_opacity(layer.image, alpha) if alpha < 0.999 else layer.image
        return image, layer.x + int(round((1.0 - e) * dx)), layer.y
    if anim == "slide_y":
        dy = int(params.get("dy", 32))
        alpha = e if params.get("fade", False) else 1.0
        image = apply_opacity(layer.image, alpha) if alpha < 0.999 else layer.image
        return image, layer.x, layer.y + int(round((1.0 - e) * dy))
    if anim == "wipe":
        width = max(1, int(round(layer.image.width * e)))
        return layer.image.crop((0, 0, width, layer.image.height)), layer.x, layer.y
    if anim == "wipe_center":
        total = layer.image.width
        width = max(1, int(round(total * e)))
        left = (total - width) // 2
        return layer.image.crop((left, 0, left + width, layer.image.height)), layer.x + left, layer.y
    if anim == "wipe_v":
        height = max(1, int(round(layer.image.height * e)))
        return layer.image.crop((0, 0, layer.image.width, height)), layer.x, layer.y
    # Safe default.
    image = apply_opacity(layer.image, e)
    return image, layer.x, layer.y


class SceneRenderer:
    def __init__(self, plan: ScenePlan) -> None:
        self.plan = plan
        self._final_rgb: Image.Image | None = None
        self._final_bytes: bytes | None = None

    def _compose_final(self) -> Image.Image:
        canvas = self.plan.background.copy()
        for layer in self.plan.layers:
            _blit(canvas, layer.image, layer.x, layer.y)
        return canvas.convert("RGB")

    def final_rgb(self) -> Image.Image:
        if self._final_rgb is None:
            self._final_rgb = self._compose_final()
        return self._final_rgb

    def final_bytes(self) -> bytes:
        if self._final_bytes is None:
            self._final_bytes = self.final_rgb().tobytes()
        return self._final_bytes

    def _compose_at(self, t: float) -> Image.Image:
        canvas = self.plan.background.copy()
        for layer in self.plan.layers:
            result = _evaluate_layer(layer, t)
            if result is None:
                continue
            image, x, y = result
            _blit(canvas, image, x, y)
        return canvas.convert("RGB")

    def frame_rgb(self, local_t: float) -> Image.Image:
        t = max(0.0, float(local_t))
        if t >= self.plan.timing.settle_s - 1e-9:
            return self.final_rgb().copy()
        return self._compose_at(t)

    def frame_bytes(self, local_t: float) -> bytes:
        t = max(0.0, float(local_t))
        if t >= self.plan.timing.settle_s - 1e-9:
            return self.final_bytes()
        return self._compose_at(t).tobytes()


@dataclass
class PreparedProject:
    project: Project
    plans: list[ScenePlan]
    renderers: list[SceneRenderer]
    spans: tuple[FrameSpan, ...]
    total_frames: int


def prepare_project(project: Project) -> PreparedProject:
    plans = plan_project(project)
    renderers = [SceneRenderer(plan) for plan in plans]
    spans = frame_spans(project)
    return PreparedProject(
        project=project,
        plans=plans,
        renderers=renderers,
        spans=spans,
        total_frames=round(project.duration_s * FPS),
    )


def render_still(project: Project, shot_index: int, local_t: float) -> Image.Image:
    """Convenience for previews and tests. Reads the same plan as video output."""
    plans = plan_project(project)
    return SceneRenderer(plans[shot_index]).frame_rgb(local_t)
