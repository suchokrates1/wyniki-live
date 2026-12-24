"""Validate and store the public-site brand of a series."""
from __future__ import annotations

from typing import Any

from ..database.series_brand import COLOUR_FIELDS, TEXT_FIELDS, set_brand_text
from .series_colour import validate_accent, validate_header

MAX_SHORT = 30
MAX_TAGLINE = 200


class InvalidBrand(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _text(value: Any, field: str, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) > limit:
        raise InvalidBrand(f"{field} is too long")
    return text


def prepare(data: dict[str, Any]) -> dict[str, Any]:
    """Validated brand fields present in data. Raises InvalidBrand or InvalidColour."""
    fields: dict[str, Any] = {}
    if "short_name" in data:
        fields["short_name"] = _text(data.get("short_name"), "short_name", MAX_SHORT)
    if "tagline" in data:
        fields["tagline"] = _text(data.get("tagline"), "tagline", MAX_TAGLINE)
    if "color_light" in data:
        fields["color_light"] = validate_accent(data.get("color_light"), "color_light", "light")
    if "color_dark" in data:
        fields["color_dark"] = validate_accent(data.get("color_dark"), "color_dark", "dark")
    if "color_header" in data:
        fields["color_header"] = validate_header(data.get("color_header"))
    return fields


def apply(series_id: int, data: dict[str, Any]) -> None:
    """Write the brand fields present in data. Raises InvalidBrand or InvalidColour."""
    fields = prepare(data)
    if fields:
        set_brand_text(series_id, fields)


def wants_brand(data: dict[str, Any]) -> bool:
    return any(key in data for key in (*TEXT_FIELDS, *COLOUR_FIELDS))
