"""Series brand colours: #rrggbb only, WCAG AA against the surfaces they paint.

The public stylesheet uses --accent as text on the page and the card, and
--accent-strong as a fill with --accent-on on it. --header-bg carries --header-fg
and the header controls. Empty means that part keeps the site's normal look.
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


def validate_accent(value: Any, field: str, theme: str) -> str:
    """Accent of one theme: text on page and card, and a fill that can carry black or white."""
    colour = parse_colour(value, field)
    if not colour:
        return ""
    ink = text_on(colour)
    _need(ink, colour, field, "against the text on it")
    _need(colour, PAGE[theme], field, "as text on the page background")
    _need(colour, CARD[theme], field, "as text on the card background")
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
    wash = 0.10 if theme == "light" else 0.18
    return {
        "--accent": accent,
        "--accent-strong": accent,
        "--accent-on": text_on(accent),
        "--accent-bg": _rgba(accent, wash),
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


def css_block(brand: dict[str, Any]) -> str:
    """A style block for first paint. Only #rrggbb and computed tokens go in."""
    light = theme_vars(str(brand.get("color_light") or ""), "light")
    dark = theme_vars(str(brand.get("color_dark") or ""), "dark")
    header = header_vars(str(brand.get("color_header") or ""))
    rules = []
    root = {**light, **header}
    night = {**dark, **header}
    if root:
        rules.append(":root{" + "".join(f"{key}:{value};" for key, value in root.items()) + "}")
    if night:
        body = "".join(f"{key}:{value};" for key, value in night.items())
        rules.append(f'[data-theme="dark"]{{{body}}}')
        rules.append(f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{body}}}}}')
    return "".join(rules)
