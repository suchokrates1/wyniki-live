"""Small readers that collect every rules-document fault instead of stopping at the first."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .numbers import is_int, parse_points
from .types import ROUNDS


def add(problems: list[str], path: str, message: str) -> None:
    problems.append(f"{path}: {message}" if path else message)


def as_object(value: Any, path: str, problems: list[str]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        add(problems, path, "must be an object")
        return None
    return value


def unknown_keys(data: Mapping[str, Any], allowed: Sequence[str], path: str, problems: list[str]) -> None:
    extra = sorted(set(data) - set(allowed))
    for key in extra:
        add(problems, f"{path}.{key}" if path else str(key), "unknown key")


def require_keys(data: Mapping[str, Any], required: Sequence[str], path: str, problems: list[str]) -> None:
    for key in required:
        if key not in data:
            add(problems, f"{path}.{key}" if path else key, "is required")


def read_bool(value: Any, path: str, problems: list[str]) -> bool | None:
    if not isinstance(value, bool):
        add(problems, path, "must be true or false")
        return None
    return value


def read_text(value: Any, path: str, problems: list[str]) -> str | None:
    if not isinstance(value, str):
        add(problems, path, "must be text")
        return None
    return value


def read_positive_int(value: Any, path: str, problems: list[str], *, maximum: int | None = None) -> int | None:
    if not is_int(value) or value < 1:
        add(problems, path, "must be an integer of at least 1")
        return None
    if maximum is not None and value > maximum:
        add(problems, path, f"must be at most {maximum}")
        return None
    return value


def read_limit(value: Any, path: str, problems: list[str]) -> int | None | object:
    """N or null. Returns a sentinel when the value is unusable so the caller can skip it."""
    if value is None:
        return None
    if not is_int(value) or value < 1:
        add(problems, path, "must be null or an integer of at least 1")
        return _BAD
    return value


_BAD = object()


def is_bad(value: object) -> bool:
    return value is _BAD


def read_choice(value: Any, allowed: Sequence[str], path: str, problems: list[str]) -> str | None:
    if not isinstance(value, str) or value not in allowed:
        add(problems, path, "must be one of " + ", ".join(allowed))
        return None
    return value


def read_points_number(value: Any, path: str, problems: list[str]):
    number = parse_points(value)
    if number is None:
        add(problems, path, "must be a number from 0 to 1000000 with at most two decimals")
    return number


def read_sources(value: Any, path: str, problems: list[str]) -> tuple[str, ...] | None:
    from .types import SOURCE_NAMES

    if not isinstance(value, list) or not value:
        add(problems, path, "must be a non-empty list")
        return None
    seen: set[str] = set()
    names: list[str] = []
    ok = True
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if not isinstance(item, str) or item not in SOURCE_NAMES:
            add(problems, item_path, "must be one of " + ", ".join(SOURCE_NAMES))
            ok = False
            continue
        if item in seen:
            add(problems, item_path, "is listed twice")
            ok = False
            continue
        seen.add(item)
        names.append(item)
    return tuple(names) if ok else None


def read_round_table(value: Any, path: str, problems: list[str]) -> dict[str, Any] | None:
    data = as_object(value, path, problems)
    if data is None:
        return None
    if not data:
        add(problems, path, "must not be empty")
        return None
    unknown_keys(data, ROUNDS, path, problems)
    table: dict[str, Any] = {}
    last = None
    last_name = None
    for name in ROUNDS:
        if name not in data:
            continue
        number = read_points_number(data[name], f"{path}.{name}", problems)
        if number is None:
            continue
        if last is not None and number > last:
            add(problems, f"{path}.{name}", f"must not rise above {path}.{last_name}")
        table[name] = number
        last = number
        last_name = name
    return table


def read_place_table(value: Any, path: str, problems: list[str]) -> tuple[Any, ...] | None:
    if not isinstance(value, list):
        add(problems, path, "must be a list")
        return None
    if not value:
        add(problems, path, "must not be empty")
        return None
    table: list[Any] = []
    last = None
    ok = True
    for index, item in enumerate(value):
        number = read_points_number(item, f"{path}[{index}]", problems)
        if number is None:
            ok = False
            continue
        if last is not None and number > last:
            add(problems, f"{path}[{index}]", "must not rise from a better place")
            ok = False
        table.append(number)
        last = number
    return tuple(table) if ok else None
