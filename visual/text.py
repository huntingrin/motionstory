"""Chinese and mixed-script wrapping, fitting hints, and tight text layers."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from .errors import VisualError
from .fonts import FontResolver

HARD_BREAK_RE = re.compile(r"\r\n|\r|\n|\||｜")
TOKEN_RE = re.compile(
    r"\d[\d.,:/+%％\-–—]*"
    r"(?:[ \t]*(?:万|亿|千|百|个|次|分钟|秒|小时|年|月|日|天|人|条|盏|公里|米|岁|点|分|元|块|步|层|页|份|位|种|件|本|张))?"
    r"|[A-Za-z][A-Za-z0-9_'’\-.]*"
    r"|[ \t]+"
    r"|.",
    re.S,
)
TOKEN_UNIT_RE = re.compile(r"[A-Za-z0-9]")
CJK_RE = re.compile(r"[\u3400-\u9fff]")
CLOSING_PUNCT = set("，。、；：？！,.;:?!）)》」』】〕］｝”’")
OPENING_PUNCT = set("（(《「『【〔［｛“‘")
SOFT_BREAK_AFTER = set("，,：:；;。．.？！?!、")


@dataclass(frozen=True)
class FittedText:
    size: int
    lines: tuple[str, ...]
    pitch: int
    height: int


def normalize_breaks(text: str) -> list[str]:
    """Split on explicit visual breaks. The separators are typography, not copy."""
    raw = HARD_BREAK_RE.split(text.replace("\r\n", "\n").replace("\r", "\n"))
    paragraphs = [re.sub(r"[ \t]+", " ", part).strip() for part in raw]
    return [part for part in paragraphs if part]


def visible_content(text: str) -> str:
    """Text with visual line separators removed, used to verify copy preservation."""
    return "".join(part.replace(" ", "") for part in normalize_breaks(text))


def _tokens(paragraph: str) -> list[str]:
    return TOKEN_RE.findall(paragraph)


def _is_word_token(token: str) -> bool:
    return bool(TOKEN_UNIT_RE.search(token))


def _width(font: ImageFont.FreeTypeFont, text: str) -> float:
    return float(font.getlength(text))


def _split_oversize_token(token: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    if _width(font, token) <= max_width or len(token) <= 1:
        return [token]
    chunks: list[str] = []
    current = ""
    for char in token:
        trial = current + char
        if current and _width(font, trial) > max_width:
            chunks.append(current)
            current = char
        else:
            current = trial
    if current:
        chunks.append(current)
    return chunks


def _starts_closing(token: str) -> bool:
    stripped = token.lstrip()
    return bool(stripped) and stripped[0] in CLOSING_PUNCT


def _line_has_base(tokens: list[str]) -> bool:
    return any(
        ch not in CLOSING_PUNCT and not ch.isspace()
        for token in tokens
        for ch in token
    )


def _base_char_count(line: str) -> int:
    return sum(1 for ch in line if ch not in CLOSING_PUNCT and not ch.isspace())


def _wrap_kinsoku(paragraph: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Greedy CJK/Latin wrapping with strict line-start and line-end rules.

    Closing punctuation and closing quotes never start a line: when one does not
    fit, preceding tokens move to the next line with it. Opening punctuation
    never ends a line. Every returned line stays within max_width.
    """
    raw_tokens = _tokens(paragraph.strip())
    if not raw_tokens:
        return []
    tokens: list[str] = []
    for raw in raw_tokens:
        if _is_word_token(raw):
            tokens.extend(_split_oversize_token(raw, font, max_width))
        else:
            tokens.append(raw)
    lines: list[list[str]] = []
    line: list[str] = []

    def emit(candidate: list[str]) -> None:
        if "".join(candidate).strip():
            lines.append(candidate)

    for token in tokens:
        if token.isspace():
            if line and not line[-1].isspace():
                line.append(token)
            continue
        if not line:
            line = [token]
            continue
        candidate = "".join(line) + token
        if _width(font, candidate) <= max_width:
            line.append(token)
            continue
        while line and line[-1].isspace():
            line.pop()
        if _starts_closing(token):
            carried = [token]
            while line:
                carried.insert(0, line.pop())
                left = "".join(line).strip()
                if not _line_has_base(carried):
                    continue
                left_ok = not left or left[-1] not in OPENING_PUNCT
                right_fits = _width(font, "".join(carried).strip()) <= max_width
                if left_ok and (right_fits or not left):
                    break
            emit(line)
            line = carried
            continue
        # A non-closing token must not leave opening punctuation stranded above it.
        carried = [token]
        while line:
            left = "".join(line).rstrip()
            if not left or left[-1] not in OPENING_PUNCT:
                break
            carried.insert(0, line.pop())
        emit(line)
        line = carried
    emit(line)

    # Defensive pass: an unavoidable early break must not leave the last line
    # made only of punctuation or closing quotes when a preceding glyph can join.
    while len(lines) > 1 and not _line_has_base(lines[-1]):
        previous = lines[-2]
        while previous and previous[-1].isspace():
            previous.pop()
        if not previous:
            break
        moved: list[str] = []
        while previous:
            trial = "".join([previous[-1]] + moved + lines[-1]).strip()
            if _width(font, trial) > max_width:
                break
            moved.insert(0, previous.pop())
            if _line_has_base(moved):
                break
        if not moved:
            break
        lines[-1] = moved + lines[-1]
        if not "".join(previous).strip():
            lines.pop(-2)
        else:
            break
    return ["".join(parts).strip() for parts in lines if "".join(parts).strip()]


def wrap_paragraph(paragraph: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Wrap a paragraph, preferring a clause break when the greedy tail would be tiny."""
    lines = _wrap_kinsoku(paragraph, font, max_width)
    if len(lines) < 2 or _base_char_count(lines[-1]) > 2:
        return lines
    tokens = _tokens(paragraph.strip())
    if len(tokens) < 2:
        return lines
    best = lines
    best_score = _slack_score(lines, font, max_width)
    for cut in range(1, len(tokens)):
        if tokens[cut - 1][-1:] not in SOFT_BREAK_AFTER:
            continue
        left = "".join(tokens[:cut]).strip()
        right = "".join(tokens[cut:]).strip()
        if not left or not right:
            continue
        candidate = _wrap_kinsoku(left, font, max_width) + _wrap_kinsoku(right, font, max_width)
        if len(candidate) > len(lines):
            continue
        if any(
            _starts_closing(line) or _base_char_count(line) == 0 or _width(font, line) > max_width + 1e-6
            for line in candidate
        ):
            continue
        score = _slack_score(candidate, font, max_width)
        if score < best_score:
            best = candidate
            best_score = score
    return best


def _slack_score(lines: list[str], font: ImageFont.FreeTypeFont, max_width: float) -> float:
    return sum((max_width - _width(font, line)) ** 2 for line in lines)


def wrap_paragraph_clauses(paragraph: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Prefer clause boundaries when wrapping quotations and short prose."""
    clauses: list[str] = []
    current = ""
    index = 0
    trailing = set("”’」』）》】")
    while index < len(paragraph):
        ch = paragraph[index]
        current += ch
        index += 1
        if ch in SOFT_BREAK_AFTER:
            while index < len(paragraph) and paragraph[index] in trailing:
                current += paragraph[index]
                index += 1
            clauses.append(current.strip())
            current = ""
    if current.strip():
        clauses.append(current.strip())
    clauses = [item for item in clauses if item]
    if len(clauses) <= 1:
        return wrap_paragraph(paragraph, font, max_width)
    lines: list[str] = []
    line = ""
    for clause in clauses:
        trial = line + clause
        if line and _width(font, trial) > max_width:
            lines.append(line.strip())
            line = clause
        else:
            line = trial
        if _width(font, line) > max_width:
            parts = wrap_paragraph(line, font, max_width)
            lines.extend(parts[:-1])
            line = parts[-1] if parts else ""
    if line.strip():
        lines.append(line.strip())
    return [item for item in lines if item]


def wrap_paragraphs(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: float,
    *,
    balanced: bool = False,
    clause_break: bool = False,
) -> list[str]:
    lines: list[str] = []
    for paragraph in normalize_breaks(text):
        if clause_break:
            wrapped = wrap_paragraph_clauses(paragraph, font, max_width)
        else:
            wrapped = wrap_paragraph(paragraph, font, max_width)
            if balanced and len(wrapped) == 2:
                wrapped = _balance_two_lines(paragraph, font, max_width, wrapped)
        lines.extend(wrapped)
    return lines


def _balance_two_lines(
    paragraph: str, font: ImageFont.FreeTypeFont, max_width: float, wrapped: list[str]
) -> list[str]:
    first, second = wrapped
    if len(first) - len(second) <= 4:
        return wrapped
    tokens = _tokens(paragraph.strip())
    if len(tokens) < 3:
        return wrapped
    best = wrapped
    best_gap = abs(len(first) - len(second))
    for cut in range(1, len(tokens)):
        left = "".join(tokens[:cut]).strip()
        right = "".join(tokens[cut:]).strip()
        if not left or not right:
            continue
        # Keep number+unit or Latin words together: tokens already do that.
        if _width(font, left) > max_width and right:
            # Left may only exceed when a closing punctuation hangs; do not move more.
            if cut > 1:
                break
        if _width(font, right) > max_width + font.size * 0.9:
            continue
        if left[-1] in OPENING_PUNCT or right[0] in CLOSING_PUNCT:
            continue
        gap = abs(len(left) - len(right))
        # Prefer breaks after punctuation slightly, then the most even split.
        bonus = -1 if left[-1] in SOFT_BREAK_AFTER else 0
        score = gap + bonus
        if score < best_gap or (score == best_gap and gap < abs(len(best[0]) - len(best[1]))):
            best_gap = gap
            best = [left, right]
    return best


def phrase_lines(text: str) -> list[str]:
    """Headline phrases. Explicit breaks always win; a mid-sentence comma can
    shape a short display title into two deliberate lines without changing copy."""
    paragraphs = normalize_breaks(text)
    out: list[str] = []
    for paragraph in paragraphs:
        length = len(paragraph.replace(" ", ""))
        if 8 <= length <= 28:
            split_at = _best_phrase_break(paragraph)
            if split_at:
                left, right = paragraph[:split_at].strip(), paragraph[split_at:].strip()
                if left and right:
                    out.extend([left, right])
                    continue
        out.append(paragraph)
    return out


def _best_phrase_break(paragraph: str) -> int | None:
    candidates: list[tuple[int, int]] = []
    for idx, char in enumerate(paragraph[:-1], start=1):
        if char in "，,：:；;。":
            left = paragraph[:idx].strip()
            right = paragraph[idx:].strip()
            if len(left) >= 2 and len(right) >= 2:
                candidates.append((abs(len(left) - len(right)), idx))
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def measure_fit(
    resolver: FontResolver,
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
    step: int = 2,
) -> FittedText:
    """Choose the largest size whose wrapped lines fit both bounds. Never truncates."""
    hard_min = min(min_size, 10)
    sizes = list(range(int(max_size), hard_min - 1, -max(1, int(step))))
    if sizes[-1] != hard_min:
        sizes.append(hard_min)
    for size in sizes:
        face = resolver.get(role, size)
        if split_display:
            lines: list[str] = []
            phrases = phrase_lines(text)
            wrapped_parts = [wrap_paragraph(phrase, face, max_width) for phrase in phrases]
            # Prefer shrinking a phrase onto one clean line over leaving a short
            # orphan tail such as a split two-character verb. Below display size
            # 56 px, wrap normally if a single phrase is genuinely too long.
            if any(len(part) > 1 for part in wrapped_parts) and size > max(hard_min, 56):
                continue
            for part in wrapped_parts:
                lines.extend(part)
        else:
            lines = wrap_paragraphs(text, face, max_width, balanced=balanced, clause_break=clause_break)
        if not lines:
            continue
        # Tight Chinese ink boxes include a few pixels of FreeType side bearing;
        # keep at least 10 px of line slot above the nominal size at small sizes.
        pitch = max(int(round(size * line_height)), size + 10)
        height = len(lines) * pitch
        if height <= max_height:
            return FittedText(size=size, lines=tuple(lines), pitch=pitch, height=height)
    raise VisualError(f"文本无法在给定区域完整显示：{text!r}")


def reading_units(text: str) -> float:
    """Estimate reading load from copy alone. Timings adapt to this number."""
    units = 0.0
    i = 0
    while i < len(text):
        match = re.match(r"[A-Za-z0-9]+", text[i:])
        if match:
            units += max(1.0, 0.4 * len(match.group(0)))
            i += len(match.group(0))
            continue
        ch = text[i]
        i += 1
        if ch.isspace():
            if ch == "\n":
                units += 0.35
            continue
        if ch in HARD_BREAK_RE.pattern and ch in "|｜":
            units += 0.35
        elif ch in "，,、；;":
            units += 0.35
        elif ch in "。！？!?…":
            units += 0.7
        elif ch in ":：":
            units += 0.3
        elif ch in "%＋+×=≈~-–—":
            units += 0.25
        elif CJK_RE.match(ch) or ch.isalnum():
            units += 1.0
    return units


def make_text_layer(
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: str | tuple[int, ...],
    *,
    pad: int = 2,
) -> Image.Image:
    """Rasterise one line tightly. RAQM shapes mixed Chinese/Latin on a shared baseline."""
    if not text:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1), (0, 0, 0, 0)))
    bbox = probe.textbbox((0, 0), text, font=font, anchor="ls")
    left, top, right, bottom = (math.floor(bbox[0]), math.floor(bbox[1]), math.ceil(bbox[2]), math.ceil(bbox[3]))
    width = max(1, right - left + pad * 2)
    height = max(1, bottom - top + pad * 2)
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.text((pad - left, pad - top), text, font=font, fill=fill, anchor="ls")
    return layer


def rounded_mask(width: int, height: int, radius: int) -> Image.Image:
    """Anti-aliased rounded rectangle mask."""
    ss = 2
    mask = Image.new("L", (width * ss, height * ss), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width * ss - 1, height * ss - 1), radius=max(0, radius * ss), fill=255
    )
    return mask.resize((width, height), Image.Resampling.LANCZOS)
