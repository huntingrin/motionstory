"""Parameter-driven palettes selected from the free-form style description."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Surface:
    name: str
    bg_top: str
    bg_bottom: str
    fg: str
    muted: str
    accent: str
    accent_fg: str
    decor: str
    ring: str
    panel: str
    panel_border: str
    shadow: tuple[int, int, int]
    is_dark: bool
    soft_white: str


@dataclass(frozen=True)
class Theme:
    name: str
    label: str
    serif_quotes: bool
    quote_role: str
    paper: Surface
    deep: Surface
    accent: Surface

    def surface(self, name: str) -> Surface:
        return {"paper": self.paper, "deep": self.deep, "accent": self.accent}[name]


def _make_theme(name: str, label: str, serif_quotes: bool, quote_role: str, p: dict, d: dict, a: dict) -> Theme:
    return Theme(
        name=name,
        label=label,
        serif_quotes=serif_quotes,
        quote_role=quote_role,
        paper=Surface(name="paper", **p),
        deep=Surface(name="deep", **d),
        accent=Surface(name="accent", **a),
    )


THEMES: dict[str, Theme] = {
    "editorial": _make_theme(
        "editorial",
        "编辑纸本 · 暖纸黑字红印",
        True,
        "serif_bold",
        p=dict(
            bg_top="#F8F2E7", bg_bottom="#EADFCC", fg="#18130F", muted="#6E6154",
            accent="#D32635", accent_fg="#FFF8EF", decor="#D32635", ring="#D32635",
            panel="#FCF8F0", panel_border="#D9CBB4", shadow=(48, 32, 20), is_dark=False,
            soft_white="#FFF7ED",
        ),
        d=dict(
            bg_top="#17120F", bg_bottom="#291C16", fg="#FAF3E6", muted="#BEAE9B",
            accent="#FF6672", accent_fg="#241311", decor="#FF6672", ring="#FF9A72",
            panel="#221813", panel_border="#513C32", shadow=(0, 0, 0), is_dark=True,
            soft_white="#FFF7ED",
        ),
        a=dict(
            bg_top="#DA2A3A", bg_bottom="#B01829", fg="#FFF8EF", muted="#FFD9D5",
            accent="#FFF8EF", accent_fg="#A51625", decor="#FFF8EF", ring="#FFD5C2",
            panel="#E23A49", panel_border="#F5A3A9", shadow=(55, 8, 18), is_dark=True,
            soft_white="#FFF7ED",
        ),
    ),
    "noir": _make_theme(
        "noir",
        "深夜科技 · 墨蓝冷光琥珀",
        False,
        "bold",
        p=dict(
            bg_top="#151C26", bg_bottom="#0C1118", fg="#F5EFE4", muted="#9BAAB9",
            accent="#F2B455", accent_fg="#19120A", decor="#F2B455", ring="#58B9CC",
            panel="#1A232E", panel_border="#354555", shadow=(0, 0, 0), is_dark=True,
            soft_white="#FFF6E8",
        ),
        d=dict(
            bg_top="#0B1016", bg_bottom="#111A23", fg="#F6F0E5", muted="#91A2B2",
            accent="#FFC466", accent_fg="#19120A", decor="#FFC466", ring="#52B4C8",
            panel="#141D27", panel_border="#2B3B4A", shadow=(0, 0, 0), is_dark=True,
            soft_white="#FFF6E8",
        ),
        a=dict(
            bg_top="#F3BA5B", bg_bottom="#D8953A", fg="#1B140B", muted="#4B3417",
            accent="#1B140B", accent_fg="#FFF5E5", decor="#1B140B", ring="#573B1D",
            panel="#F8C772", panel_border="#FFE2A8", shadow=(55, 34, 8), is_dark=False,
            soft_white="#FFF6E8",
        ),
    ),
    "ocean": _make_theme(
        "ocean",
        "海雾蓝绿 · 清亮理性",
        False,
        "bold",
        p=dict(
            bg_top="#F5F9F6", bg_bottom="#DFEDE9", fg="#0A2933", muted="#53717A",
            accent="#0D7F8A", accent_fg="#F6FBFA", decor="#0D7F8A", ring="#0D7F8A",
            panel="#FCFEFC", panel_border="#C2D8D4", shadow=(12, 46, 54), is_dark=False,
            soft_white="#F7FCFB",
        ),
        d=dict(
            bg_top="#0A212C", bg_bottom="#113847", fg="#ECF7F4", muted="#9DBCC3",
            accent="#5AD7CE", accent_fg="#09202A", decor="#5AD7CE", ring="#F1A35A",
            panel="#102D3A", panel_border="#2B5263", shadow=(0, 0, 0), is_dark=True,
            soft_white="#F7FCFB",
        ),
        a=dict(
            bg_top="#0F8490", bg_bottom="#075D6C", fg="#F4FBFA", muted="#C7E9E8",
            accent="#F4FBFA", accent_fg="#083B45", decor="#F4FBFA", ring="#F6D7A2",
            panel="#18949F", panel_border="#9BD9DA", shadow=(5, 36, 44), is_dark=True,
            soft_white="#F7FCFB",
        ),
    ),
    "forest": _make_theme(
        "forest",
        "林间纸本 · 苔绿陶土",
        True,
        "serif_bold",
        p=dict(
            bg_top="#F8F4EA", bg_bottom="#E6EEDC", fg="#1B2B22", muted="#5F7062",
            accent="#2E6B49", accent_fg="#F8F6EC", decor="#2E6B49", ring="#C76A3B",
            panel="#FCFBF5", panel_border="#CDD8C4", shadow=(28, 48, 32), is_dark=False,
            soft_white="#FBF9F0",
        ),
        d=dict(
            bg_top="#12231B", bg_bottom="#1D392C", fg="#F0F4E9", muted="#A8BCAB",
            accent="#F2B55B", accent_fg="#23190A", decor="#F2B55B", ring="#93C9AA",
            panel="#1A3025", panel_border="#3C5B49", shadow=(0, 0, 0), is_dark=True,
            soft_white="#FBF9F0",
        ),
        a=dict(
            bg_top="#31704E", bg_bottom="#22543A", fg="#F8F6EC", muted="#CDE3D2",
            accent="#F8F6EC", accent_fg="#1B432F", decor="#F8F6EC", ring="#F1C783",
            panel="#3B7D5A", panel_border="#A7D0B2", shadow=(12, 36, 22), is_dark=True,
            soft_white="#FBF9F0",
        ),
    ),
    "clay": _make_theme(
        "clay",
        "暖陶生活 · 赭红杏橙",
        True,
        "serif_bold",
        p=dict(
            bg_top="#FBF1E7", bg_bottom="#EFDCCB", fg="#2C1B16", muted="#7D6257",
            accent="#BE4A29", accent_fg="#FFF8F1", decor="#BE4A29", ring="#D97745",
            panel="#FFF8F1", panel_border="#E5C9B6", shadow=(58, 30, 20), is_dark=False,
            soft_white="#FFF9F3",
        ),
        d=dict(
            bg_top="#281713", bg_bottom="#3B211A", fg="#FBF0E4", muted="#CDB1A3",
            accent="#FFA06B", accent_fg="#2A130B", decor="#FFA06B", ring="#F6C28A",
            panel="#34201A", panel_border="#5E3C30", shadow=(0, 0, 0), is_dark=True,
            soft_white="#FFF9F3",
        ),
        a=dict(
            bg_top="#CA5733", bg_bottom="#A43D20", fg="#FFF8F1", muted="#FBDACD",
            accent="#FFF8F1", accent_fg="#6E2513", decor="#FFF8F1", ring="#FFE1B8",
            panel="#D46643", panel_border="#F5C1A8", shadow=(56, 20, 8), is_dark=True,
            soft_white="#FFF9F3",
        ),
    ),
}

# Order matters only for equal weights. Longer or stronger phrases carry more weight.
STYLE_HINTS: list[tuple[str, list[tuple[str, int]]]] = [
    (
        "editorial",
        [
            ("红白黑", 8), ("红白", 5), ("编辑", 5), ("杂志", 4), ("报刊", 4), ("社论", 4),
            ("纪实", 3), ("新闻", 3), ("纸本", 4), ("印刷", 3), ("复古", 2), ("观察", 2),
            ("纸", 2), ("editorial", 8), ("magazine", 5), ("newspaper", 5), ("vintage", 3),
        ],
    ),
    (
        "ocean",
        [
            ("海雾", 8), ("蓝绿", 7), ("清爽", 4), ("理性", 3), ("科研", 3),
            ("蓝", 4), ("海", 3), ("青", 2), ("冰", 2), ("清", 1),
            ("ocean", 8), ("blue", 4), ("teal", 5), ("cyan", 4), ("clinical", 3),
        ],
    ),
    (
        "forest",
        [
            ("森林", 8), ("自然", 5), ("植物", 4), ("山野", 5), ("田园", 4), ("治愈", 3),
            ("绿", 4), ("林", 3), ("山", 2), ("田", 2), ("草", 2),
            ("forest", 8), ("green", 4), ("botanical", 5), ("nature", 4),
        ],
    ),
    (
        "clay",
        [
            ("暖陶", 8), ("手作", 4), ("人情", 3), ("烟火", 4), ("温润", 4),
            ("橙", 4), ("暖", 3), ("陶", 4), ("杏", 2), ("土", 2),
            ("clay", 8), ("warm", 4), ("orange", 4), ("terracotta", 6), ("craft", 3),
        ],
    ),
    (
        "noir",
        [
            ("深色", 7), ("暗色", 7), ("黑色", 4), ("极简黑", 7), ("深夜", 7), ("霓虹", 5),
            ("科技", 4), ("未来", 4), ("极简", 2), ("电影感", 3), ("夜", 3), ("暗", 4),
            ("noir", 9), ("dark", 7), ("tech", 5), ("night", 5), ("neon", 5), ("cinema", 4),
        ],
    ),
]


def select_theme(style: str, direction: str = "") -> Theme:
    """Choose one of five local palettes from free-form Chinese or English hints."""
    haystack = f"{style}\n{direction}".casefold()
    best_name = "editorial"
    best_score = 0
    for name, hints in STYLE_HINTS:
        score = 0
        for token, weight in hints:
            needle = token.casefold()
            if needle in haystack:
                score += weight
                if haystack.count(needle) > 1:
                    score += weight
        if score > best_score:
            best_name = name
            best_score = score
    return THEMES[best_name]
