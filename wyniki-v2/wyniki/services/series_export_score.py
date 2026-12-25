"""Score a match the way the public bracket and history already do."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from ..database.bracket_standings import _build_set_detail, _format_set_score, _is_empty_set
from .phase_codes import GROUP_PHASE, label_category, parse_phase, phase_fields


def parse_sets(raw: Any) -> list[dict[str, Any]]:
    if not raw:
        return []
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict) and not _is_empty_set(item)]


def set_details(raw: Any) -> list[dict[str, Any]]:
    return [_build_set_detail(item) for item in parse_sets(raw)]


def sets_text(raw: Any) -> str:
    return "  ".join(_format_set_score(item) for item in parse_sets(raw))


def utc_stamp(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def match_category(row: dict[str, Any], labels: dict[int, str], groups: dict[int, str]) -> str:
    category_id = row.get("category_id")
    if category_id and int(category_id) in labels:
        return labels[int(category_id)]
    group_id = row.get("bracket_group_id")
    if group_id and int(group_id) in groups:
        name = groups[int(group_id)]
        return name.split(" — ")[0].strip()
    phase = row.get("phase") or GROUP_PHASE
    return (label_category(phase) or "").strip()


def match_round(row: dict[str, Any]) -> str:
    fields = phase_fields(row.get("phase"), {
        "stage": row.get("stage"), "draw": row.get("draw"),
        "round": row.get("round"), "category_id": row.get("category_id"),
    })
    return str(fields.get("round") or "")


def match_group_name(row: dict[str, Any], groups: dict[int, str]) -> str:
    group_id = row.get("bracket_group_id")
    if group_id and int(group_id) in groups:
        return groups[int(group_id)]
    code = parse_phase(row.get("phase"))
    if code and code.stage == "group":
        return str(row.get("phase") or "")
    return ""


def ended_word(reason: Any) -> str:
    text = str(reason or "normal").strip().lower()
    return text or "normal"


def court_label(court_id: Any, courts: dict[str, str]) -> str:
    """A real court name. The office writes results on a virtual court `office-<id>`."""
    key = str(court_id or "")
    if not key or key.startswith("office-"):
        return ""
    return courts.get(key) or key
