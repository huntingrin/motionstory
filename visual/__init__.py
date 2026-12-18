"""motionstory visual renderer: parameter-driven 1080p silent MP4 from timeline.json."""

from .encoder import render_project_video
from .errors import VisualError
from .layouts import plan_project, compute_timing, resolve_layout_name, source_credit_text
from .renderer import prepare_project, render_still
from .timeline import FPS, HEIGHT, WIDTH, load_project, parse_timeline

__all__ = [
    "FPS",
    "HEIGHT",
    "WIDTH",
    "VisualError",
    "compute_timing",
    "load_project",
    "parse_timeline",
    "plan_project",
    "prepare_project",
    "render_project_video",
    "render_still",
    "resolve_layout_name",
    "source_credit_text",
]
