"""Series brand colours: #rrggbb only, WCAG AA against the surfaces they paint.

The public stylesheet uses --accent as text on the page, the card, and the
accent wash, and --accent-strong as a fill with --accent-on on it. --header-bg
carries --header-fg and the header controls. Empty means that part keeps the
site's normal look.
"""
from __future__ import annotations

import re
from typing import Any

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# From frontend/src/main.css
PAGE = {"light": "#ffffff", "dark": "#0b0f14"}
CARD = {"light": "#f0f2f5", "dark": "#101825"}
BLACK = "#000000"
WHITE = "#ffffff"
AA = 4.5
WASH = {"light": 0.10, "dark": 0.18}
LIGHT_DEFAULT = {
    "--accent": "#0a5fd0",
    "--accent-strong": "#0a5fd0",
    "--accent-on": "#fff",
    "--accent-bg": "rgba(11, 110, 253, 0.10)",
    "--focus": "#0a5fd0",
}
DARK_DEFAULT = {
    "--accent": "#9ad1ff",
    "--accent-strong": "#2563eb",
    "--accent-on": "#fff",
    "--accent-bg": "rgba(37, 99, 235, 0.18)",
    "--focus": "#ffe08a",
}


class InvalidColour(ValueError):
    """The value cannot be stored as a series brand colour."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def parse_colour(value: Any, field: str) -> str:
    """'#rrggbb' in lower case, or '' to clear. Anything else is refused."""
    text = str(value or "").strip()
    if text == "":
        return ""
    if not HEX.fullmatch(text):
        raise InvalidColour(f"{field} must be #rrggbb")
    return text.lower()


def _channel(part: int) -> float:
    value = part / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(colour: str) -> float:
    raw = colour[1:]
    red, green, blue = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def contrast(one: str, two: str) -> float:
    lighter, darker = sorted((luminance(one), luminance(two)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def text_on(colour: str) -> str:
    """Black or white, whichever has more contrast on this colour."""
    return BLACK if contrast(BLACK, colour) >= contrast(WHITE, colour) else WHITE


def _need(colour: str, against: str, field: str, role: str) -> None:
    if contrast(colour, against) < AA:
        raise InvalidColour(f"{field} fails WCAG AA 4.5:1 {role}")


def _composite(fg: str, bg: str, alpha: float) -> str:
    mixed = []
    for index in (1, 3, 5):
        mixed.append(round(int(fg[index:index + 2], 16) * alpha + int(bg[index:index + 2], 16) * (1 - alpha)))
    return "#{:02x}{:02x}{:02x}".format(*mixed)


def validate_accent(value: Any, field: str, theme: str) -> str:
    """Accent of one theme: text on page, card and wash, and a fill that can carry black or white."""
    colour = parse_colour(value, field)
    if not colour:
        return ""
    ink = text_on(colour)
    _need(ink, colour, field, "against the text on it")
    _need(colour, PAGE[theme], field, "as text on the page background")
    _need(colour, CARD[theme], field, "as text on the card background")
    wash = WASH[theme]
    _need(colour, _composite(colour, PAGE[theme], wash), field, "as text on the accent wash over the page")
    _need(colour, _composite(colour, CARD[theme], wash), field, "as text on the accent wash over the card")
    return colour


def validate_header(value: Any) -> str:
    """Header background: black or white text on it must reach WCAG AA."""
    colour = parse_colour(value, "color_header")
    if not colour:
        return ""
    _need(text_on(colour), colour, "color_header", "against the text on it")
    return colour


def _rgba(colour: str, alpha: float) -> str:
    raw = colour[1:]
    red, green, blue = int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
    return f"rgba({red}, {green}, {blue}, {alpha})"


def theme_vars(accent: str, theme: str) -> dict[str, str]:
    """CSS variables that follow the accent of one theme. Empty accent leaves them unset."""
    if not accent:
        return {}
    return {
        "--accent": accent,
        "--accent-strong": accent,
        "--accent-on": text_on(accent),
        "--accent-bg": _rgba(accent, WASH[theme]),
        "--focus": accent,
    }


def header_vars(header: str) -> dict[str, str]:
    """Header background, its text, and the controls that sit on it."""
    if not header:
        return {}
    ink = text_on(header)
    if ink == WHITE:
        control_bg, control_border = "rgba(255, 255, 255, 0.12)", "rgba(255, 255, 255, 0.28)"
    else:
        control_bg, control_border = "rgba(0, 0, 0, 0.08)", "rgba(0, 0, 0, 0.22)"
    return {
        "--header-bg": header,
        "--header-fg": ink,
        "--header-control-bg": control_bg,
        "--header-control-border": control_border,
    }


def _rule(selector: str, values: dict[str, str]) -> str:
    return selector + "{" + "".join(f"{key}:{value};" for key, value in values.items()) + "}"


def css_block(brand: dict[str, Any]) -> str:
    """A style block for first paint. Each theme keeps its own accent; unset parts stay default."""
    light = theme_vars(str(brand.get("color_light") or ""), "light")
    dark = theme_vars(str(brand.get("color_dark") or ""), "dark")
    header = header_vars(str(brand.get("color_header") or ""))
    if not (light or dark or header):
        return ""
    rules: list[str] = []
    root = {**light, **header}
    if root:
        rules.append(_rule(":root", root))
        rules.append(_rule('[data-theme="light"]', root))
    night = {**(dark or (DARK_DEFAULT if light else {})), **header}
    if night:
        rules.append(_rule('[data-theme="dark"]', night))
        rules.append("@media (prefers-color-scheme:dark){" + _rule(':root:not([data-theme="light"])', night) + "}")
    if header:
        rules.append(".header{--focus:var(--header-fg);}")
        # The notifications panel opens inside the header but sits on the page's own card.
        rules.append(".push-panel{--focus:var(--accent);}")
    return "".join(rules)
