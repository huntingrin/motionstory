"""Raster helpers shared by layouts: grain, rings, shapes, image panels."""

from __future__ import annotations

import functools
import hashlib
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .errors import VisualError
from .text import rounded_mask

RGB = tuple[int, int, int]
RING_SPEC = tuple[float, float, tuple[int, ...], tuple[int, ...], str, float]


def hex_rgb(value: str) -> RGB:
    raw = value.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(char * 2 for char in raw)
    if len(raw) != 6:
        raise ValueError(f"无效颜色值：{value!r}")
    return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16))


def rgb_of(value: str | RGB) -> RGB:
    return hex_rgb(value) if isinstance(value, str) else tuple(value)  # type: ignore[return-value]


def rgba(value: str | RGB, alpha: int = 255) -> tuple[int, int, int, int]:
    r, g, b = rgb_of(value)
    return (r, g, b, alpha)


def ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


@functools.lru_cache(maxsize=40)
def gradient_base(surface, width: int, height: int) -> Image.Image:
    """Warm paper or deep ink wash with deterministic fine grain."""
    top = np.array(hex_rgb(surface.bg_top), dtype=np.float32)
    bottom = np.array(hex_rgb(surface.bg_bottom), dtype=np.float32)
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    ramp = np.clip(0.74 * yy + 0.26 * xx, 0.0, 1.0)
    rgb = top[None, None, :] + (bottom - top)[None, None, :] * ramp[..., None]

    # A restrained corner glow gives depth without stealing contrast from type.
    glow = np.exp(-(((xx - 0.84) / 0.46) ** 2 + ((yy - 0.10) / 0.55) ** 2))
    glow_delta = np.array([4.5, 3.0, -1.0], dtype=np.float32) if not surface.is_dark else np.array([4.0, 4.0, 5.0], dtype=np.float32)
    rgb = rgb + glow[..., None] * glow_delta[None, None, :]

    # Subtle falloff toward the lower-left corner; strong enough to feel printed, not dirty.
    vignette = 1.0 - 0.035 * ((xx - 0.9) ** 2 + (yy - 0.1) ** 2)
    rgb = rgb * vignette[..., None]
    seed = int.from_bytes(hashlib.sha256((surface.bg_top + surface.bg_bottom).encode()).digest()[:4], "big")
    rng = np.random.default_rng(seed)
    grain = rng.normal(0.0, 1.05 if not surface.is_dark else 0.75, size=(height, width, 1)).astype(np.float32)
    rgb = np.clip(rgb + grain, 0.0, 255.0).astype(np.uint8)
    alpha = np.full((height, width, 1), 255, dtype=np.uint8)
    return Image.fromarray(np.concatenate([rgb, alpha], axis=2), "RGBA")


def _rings_channel(width: int, height: int, specs: tuple[RING_SPEC, ...]) -> Image.Image:
    """Draw all ring specs into one RGBA layer with supersampled masks and no colour fringe."""
    if not specs:
        return Image.new("RGBA", (width, height), (0, 0, 0, 0))
    out = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for cx, cy, radii, widths, color, alpha in specs:
        if not radii:
            continue
        max_r = max(radii) + max(widths or (2,)) + 4
        minx = max(0, int(math.floor(cx - max_r)))
        maxx = min(width, int(math.ceil(cx + max_r)))
        miny = max(0, int(math.floor(cy - max_r)))
        maxy = min(height, int(math.ceil(cy + max_r)))
        bw, bh = maxx - minx, maxy - miny
        if bw <= 0 or bh <= 0:
            continue
        ss = 2
        mask = Image.new("L", (bw * ss, bh * ss), 0)
        draw = ImageDraw.Draw(mask)
        lcx = (cx - minx) * ss
        lcy = (cy - miny) * ss
        for index, radius in enumerate(radii):
            stroke = widths[index] if index < len(widths) else (widths[-1] if widths else 3)
            rr = radius * ss
            box = (lcx - rr, lcy - rr, lcx + rr, lcy + rr)
            draw.ellipse(box, outline=255, width=max(1, int(round(stroke * ss))))
        mask = mask.resize((bw, bh), Image.Resampling.LANCZOS)
        if alpha < 0.999:
            lut = [max(0, min(255, int(round(value * alpha)))) for value in range(256)]
            mask = mask.point(lut)
        r, g, b = rgb_of(color)
        layer = Image.new("RGBA", (bw, bh), (r, g, b, 0))
        layer.putalpha(mask)
        out.alpha_composite(layer, dest=(minx, miny))
    return out


@functools.lru_cache(maxsize=48)
def make_background(surface, width: int, height: int, ring_specs: tuple[RING_SPEC, ...] = ()) -> Image.Image:
    base = gradient_base(surface, width, height).copy()
    if ring_specs:
        rings = _rings_channel(width, height, ring_specs)
        base.alpha_composite(rings)
    return base


@functools.lru_cache(maxsize=4)
def _alpha_lut(level: int) -> tuple[int, ...]:
    fraction = level / 128.0
    return tuple(max(0, min(255, int(round(value * fraction)))) for value in range(256))


def apply_opacity(layer: Image.Image, alpha: float) -> Image.Image:
    if alpha >= 0.999:
        return layer
    level = max(0, min(128, int(round(alpha * 128))))
    if level <= 0:
        return layer
    out = layer.copy()
    out.putalpha(layer.getchannel("A").point(list(_alpha_lut(level))))
    return out


def rounded_rect_layer(
    width: int,
    height: int,
    radius: int,
    fill: str | RGB,
    *,
    outline: str | RGB | None = None,
    outline_width: int = 1,
) -> Image.Image:
    width = max(1, int(width))
    height = max(1, int(height))
    color = rgb_of(fill)
    body = Image.new("RGBA", (width, height), color + (255,))
    if outline is not None:
        draw = ImageDraw.Draw(body)
        draw.rounded_rectangle(
            (1, 1, width - 2, height - 2),
            radius=max(1, int(radius) - 1),
            outline=rgb_of(outline) + (255,),
            width=max(1, int(outline_width)),
        )
    body.putalpha(rounded_mask(width, height, radius))
    return body


def rounded_card_layer(
    width: int,
    height: int,
    radius: int,
    fill: str,
    border: str,
    shadow: RGB,
    *,
    shadow_alpha: float = 0.22,
    shadow_offset: int = 16,
    blur: int = 18,
) -> Image.Image:
    """A panel on a transparent canvas with a soft shadow below it."""
    margin = int(blur * 2 + shadow_offset)
    canvas_w, canvas_h = width + margin * 2, height + margin * 2
    shadow_mask = Image.new("L", (canvas_w, canvas_h), 0)
    ImageDraw.Draw(shadow_mask).rounded_rectangle(
        (margin, margin + shadow_offset, margin + width, margin + height + shadow_offset),
        radius=radius,
        fill=255,
    )
    shadow_mask = shadow_mask.filter(ImageFilter.GaussianBlur(blur / 2))
    shadow_mask = shadow_mask.point([int(value * shadow_alpha) for value in range(256)])
    out = Image.new("RGBA", (canvas_w, canvas_h), shadow + (0,))
    out.putalpha(shadow_mask)
    panel = rounded_rect_layer(width, height, radius, fill, outline=border, outline_width=2)
    out.alpha_composite(panel, dest=(margin, margin))
    # Keep the card origin at (margin, margin) for callers.
    return out


@functools.lru_cache(maxsize=32)
def open_image(path_text: str) -> Image.Image:
    path = Path(path_text)
    try:
        with Image.open(path) as handle:
            image = ImageOps.exif_transpose(handle).convert("RGB")
            image.load()
    except Exception as exc:
        raise VisualError(f"无法读取图片 {path}：{exc}") from exc
    return image


def contain_size(src_w: int, src_h: int, max_w: int, max_h: int) -> tuple[int, int]:
    if src_w <= 0 or src_h <= 0:
        raise VisualError("图片尺寸无效")
    scale = min(max_w / src_w, max_h / src_h)
    return max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale)))


def _cover_crop(image: Image.Image, width: int, height: int) -> Image.Image:
    sw, sh = image.size
    scale = max(width / sw, height / sh)
    nw, nh = max(width, int(math.ceil(sw * scale))), max(height, int(math.ceil(sh * scale)))
    resized = image.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - width) // 2
    top = (nh - height) // 2
    return resized.crop((left, top, left + width, top + height))


@functools.lru_cache(maxsize=12)
def make_stage_background(image_path: str, surface) -> Image.Image:
    image = open_image(image_path)
    cover = _cover_crop(image, 1920, 1080).filter(ImageFilter.GaussianBlur(44))
    wash = gradient_base(surface, 1920, 1080).convert("RGB")
    backdrop = Image.blend(wash, cover, 0.36)
    # Darken the lower caption band so small credit copy stays readable.
    arr = np.asarray(backdrop, dtype=np.float32).copy()
    yy = np.linspace(0.0, 1.0, 1080, dtype=np.float32)[:, None, None]
    lower = np.clip((yy - 0.72) / 0.28, 0.0, 1.0)
    arr = arr * (1.0 - 0.42 * lower)
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    rgb = Image.fromarray(arr, "RGB").convert("RGBA")
    return rgb


def _shadowed_panel_base(width: int, height: int, radius: int, shadow: RGB, shadow_alpha: float, margin: int, shadow_offset: int) -> Image.Image:
    canvas_w, canvas_h = width + margin * 2, height + margin * 2 + shadow_offset
    mask = Image.new("L", (canvas_w, canvas_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (margin, margin + shadow_offset, margin + width, margin + height + shadow_offset),
        radius=radius,
        fill=255,
    )
    mask = mask.filter(ImageFilter.GaussianBlur(15))
    mask = mask.point([int(value * shadow_alpha) for value in range(256)])
    base = Image.new("RGBA", (canvas_w, canvas_h), shadow + (0,))
    base.putalpha(mask)
    return base


def image_panel_layer(
    image_path: str,
    frame_w: int,
    frame_h: int,
    surface,
    *,
    radius: int = 26,
    pad: int = 22,
    shadow_margin: int = 38,
    shadow_offset: int = 14,
) -> tuple[Image.Image, dict]:
    """Build a contained, uncropped sharp image over a tinted blurred matte."""
    image = open_image(image_path)
    sw, sh = image.size
    inner_w, inner_h = frame_w - pad * 2, frame_h - pad * 2
    dw, dh = contain_size(sw, sh, inner_w, inner_h)
    base = _shadowed_panel_base(
        frame_w, frame_h, radius, surface.shadow, 0.34 if surface.is_dark else 0.24, shadow_margin, shadow_offset
    )

    # Matte: a tinted, softened crop of the same image. This is decoration only.
    matte = _cover_crop(image, frame_w, frame_h).filter(ImageFilter.GaussianBlur(30))
    matte = ImageEnhance.Brightness(matte).enhance(0.90)
    tint = Image.new("RGB", (frame_w, frame_h), rgb_of(surface.panel))
    matte = Image.blend(matte, tint, 0.70).convert("RGBA")
    matte.putalpha(rounded_mask(frame_w, frame_h, radius))

    sharp = image.resize((dw, dh), Image.Resampling.LANCZOS).convert("RGBA")
    sharp_mask = rounded_mask(dw, dh, max(8, radius - 8))
    sharp.putalpha(sharp_mask)
    sharp_x, sharp_y = (frame_w - dw) // 2, (frame_h - dh) // 2
    matte.alpha_composite(sharp, dest=(sharp_x, sharp_y))
    border_draw = ImageDraw.Draw(matte)
    border_draw.rounded_rectangle(
        (sharp_x, sharp_y, sharp_x + dw - 1, sharp_y + dh - 1),
        radius=max(8, radius - 8),
        outline=rgb_of(surface.fg) + (86,),
        width=2,
    )
    # Outer frame line on top of matte edge.
    border_draw.rounded_rectangle((1, 1, frame_w - 2, frame_h - 2), radius=radius, outline=rgb_of(surface.panel_border) + (235,), width=2)

    base.alpha_composite(matte, dest=(shadow_margin, shadow_margin))
    info = {
        "source_size": (sw, sh),
        "display_size": (dw, dh),
        "display_in_frame": (sharp_x, sharp_y, dw, dh),
        "panel_in_frame": (0, 0, frame_w, frame_h),
        "shadow_margin": shadow_margin,
        "shadow_offset": shadow_offset,
        "cropped": False,
        "matte": "tinted_blur_decoration",
    }
    return base, info


def free_image_layer(
    image_path: str,
    max_w: int,
    max_h: int,
    surface,
    *,
    radius: int = 14,
    shadow_margin: int = 28,
    shadow_offset: int = 12,
) -> tuple[Image.Image, dict]:
    """A contained sharp image with a thin edge and soft shadow; never cropped."""
    image = open_image(image_path)
    sw, sh = image.size
    dw, dh = contain_size(sw, sh, max_w, max_h)
    base = _shadowed_panel_base(dw, dh, radius, surface.shadow, 0.36, shadow_margin, shadow_offset)
    sharp = image.resize((dw, dh), Image.Resampling.LANCZOS).convert("RGBA")
    sharp.putalpha(rounded_mask(dw, dh, radius))
    draw = ImageDraw.Draw(sharp)
    draw.rounded_rectangle((1, 1, dw - 2, dh - 2), radius=radius, outline=rgb_of(surface.fg) + (62,), width=2)
    base.alpha_composite(sharp, dest=(shadow_margin, shadow_margin))
    info = {
        "source_size": (sw, sh),
        "display_size": (dw, dh),
        "display_in_frame": (0, 0, dw, dh),
        "panel_in_frame": (0, 0, dw, dh),
        "shadow_margin": shadow_margin,
        "shadow_offset": shadow_offset,
        "cropped": False,
        "matte": "none",
    }
    return base, info


def quote_mark_layer(font: ImageFont.FreeTypeFont, color: str | RGB, alpha: int = 255) -> Image.Image:
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1), (0, 0, 0, 0)))
    bbox = probe.textbbox((0, 0), "“", font=font, anchor="ls")
    left, top, right, bottom = (math.floor(bbox[0]), math.floor(bbox[1]), math.ceil(bbox[2]), math.ceil(bbox[3]))
    pad = 4
    layer = Image.new("RGBA", (right - left + pad * 2, bottom - top + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((pad - left, pad - top), "“", font=font, fill=rgba(color, alpha), anchor="ls")
    return layer
