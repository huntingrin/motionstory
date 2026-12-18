"""Discover local fonts and cache Pillow FreeType faces.

No font is bundled. Roles prefer local Source Han Sans / Noto CJK faces and
fall back through known macOS and Linux locations. A missing CJK family gives
an actionable error instead of silently rendering tofu.
"""

from __future__ import annotations

import functools
from pathlib import Path

from PIL import ImageFont

from .errors import VisualError

ROLE_ALIASES = {
    "display": "display",
    "heavy": "display",
    "bold": "bold",
    "medium": "medium",
    "regular": "regular",
    "serif_bold": "serif_bold",
    "serif_regular": "serif_regular",
    "numeric": "numeric",
    "numeric_bold": "numeric_bold",
}


def _font_roots() -> list[Path]:
    home = Path.home()
    roots = [
        Path("/Library/Fonts"),
        home / "Library/Fonts",
        Path("/System/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/usr/share/fonts/opentype/noto"),
        Path("/usr/share/fonts/truetype/noto"),
        Path("/usr/share/fonts/noto-cjk"),
        Path("/usr/share/fonts"),
    ]
    return [root for root in roots if root.is_dir()]


def _glob_first(roots: list[Path], patterns: list[str], *, prefer: list[str] | None = None) -> list[tuple[Path, int]]:
    found: list[tuple[Path, int]] = []
    for pattern in patterns:
        for root in roots:
            try:
                hits = sorted(root.glob(pattern), key=lambda p: p.name)
            except OSError:
                continue
            for hit in hits:
                if hit.is_file() and all(existing != hit for existing, _ in found):
                    found.append((hit, 0))
        if found:
            break
    if prefer and found:
        found.sort(key=lambda item: (0 if item[0].name in prefer else 1, item[0].name))
    return found


def _discover() -> dict[str, tuple[Path, int]]:
    roots = _font_roots()
    selected: dict[str, tuple[Path, int]] = {}

    def pick(role: str, patterns: list[str], *, prefer: list[str] | None = None, index: int = 0) -> None:
        hits = _glob_first(roots, patterns, prefer=prefer)
        if hits:
            selected[role] = (hits[0][0], index)

    pick("display", ["思源黑体CN-Heavy.otf", "思源黑体 CN Heavy.otf", "*SourceHanSans*Heavy*", "*NotoSansCJK*Black*", "NotoSansCJKsc-Bold.otf", "*Hiragino Sans GB*", "Arial Unicode.ttf"])
    pick("bold", ["思源黑体 CN Bold.otf", "思源黑体CN-Bold.otf", "*SourceHanSans*Bold*", "NotoSansCJKsc-Bold.otf", "STHeiti Medium.ttc", "Arial Unicode.ttf"], index=0)
    pick("medium", ["思源黑体CN-Medium.otf", "思源黑体 CN Medium.otf", "*SourceHanSans*Medium*", "NotoSansCJKsc-Medium.otf", "STHeiti Medium.ttc", "Arial Unicode.ttf"])
    pick("regular", ["思源黑体 CN Regular.otf", "思源黑体CN-Regular.otf", "*SourceHanSans*Regular*", "NotoSansCJKsc-Regular.otf", "STHeiti Light.ttc", "Arial Unicode.ttf"])
    pick("serif_bold", ["Songti.ttc"], index=1)
    pick("serif_regular", ["Songti.ttc"], index=6)
    pick("numeric", ["Inter_18pt-Black.ttf", "Inter_24pt-Black.ttf", "Inter_28pt-Black.ttf", "Inter*Black.ttf", "Inter*ExtraBold.ttf"])
    pick("numeric_bold", ["Inter_18pt-Bold.ttf", "Inter_24pt-Bold.ttf", "Inter_28pt-Bold.ttf", "Inter*Bold.ttf", "Inter*SemiBold.ttf"])

    # Resolve STHeiti index clues from fc/system collection positions safely:
    if "serif_bold" not in selected:
        serif = _glob_first(roots, ["*Songti*", "*NotoSerifCJK*", "*SourceHanSerif*"])
        if serif:
            selected["serif_bold"] = (serif[0][0], 0)
            selected["serif_regular"] = (serif[0][0], 0)
    # Inter is optional: digits and Latin in the CJK display face are fine.
    for role, fallback in (("numeric", "display"), ("numeric_bold", "bold")):
        if role not in selected and fallback in selected:
            selected[role] = selected[fallback]
    for role, fallback in (("serif_bold", "bold"), ("serif_regular", "regular")):
        if role not in selected and fallback in selected:
            selected[role] = selected[fallback]
    for role, fallback in (("display", "bold"), ("bold", "medium"), ("medium", "regular"), ("regular", "display")):
        if role not in selected and fallback in selected:
            selected[role] = selected[fallback]
    # Some STHeiti collections put Heiti SC at index 1; invalid face indices
    # are recovered lazily by the resolver.
    return selected


class FontResolver:
    def __init__(self) -> None:
        self._faces = _discover()
        self._cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
        self._resolved: dict[str, str] = {}

    @property
    def resolved_paths(self) -> dict[str, str]:
        return {role: f"{path}#{index}" for role, (path, index) in self._faces.items()}

    def _role(self, role: str) -> str:
        name = ROLE_ALIASES.get(role)
        if name is None:
            raise VisualError(f"未知字体角色：{role!r}")
        if name not in self._faces:
            raise VisualError(
                "未找到可渲染中文的本地字体。请安装思源黑体、Noto Sans CJK 或 Hiragino Sans GB 后重试。"
            )
        return name

    def get(self, role: str, size: int) -> ImageFont.FreeTypeFont:
        name = self._role(role)
        px = max(8, int(size))
        key = (name, px)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        path, index = self._faces[name]
        last_error: Exception | None = None
        for candidate_index in (index, 0):
            try:
                face = ImageFont.truetype(
                    str(path), px, index=candidate_index, layout_engine=ImageFont.Layout.RAQM
                )
                self._cache[key] = face
                self._resolved[name] = f"{path}#{candidate_index}"
                return face
            except Exception as exc:  # FreeType raises OSError / ValueError by build
                last_error = exc
        raise VisualError(f"无法加载字体 {path}：{last_error}") from last_error


@functools.lru_cache(maxsize=4)
def default_resolver() -> FontResolver:
    return FontResolver()
