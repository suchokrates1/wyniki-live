"""Apply and enforce the four restriction flags of a global player.

Admin edit and photo upload refuse a restricted field with 409. Imports, office,
organizer writes and linking leave the field empty. Unsetting a flag only allows
the data again; it does not restore what was removed.
"""
from __future__ import annotations

import os
from typing import Any

from ..config import logger, settings
from ..database.player_restrictions import (
    FLAGS,
    commit_restriction_change,
    flags_for,
    flags_of,
    player_exists,
    reapply_one,
    restricted_player_ids,
    snapshot_of,
)
from ..database.series_records import record

BIRTH_BLOCKED = "Data urodzenia tego zawodnika jest ograniczona i nie może być zapisana."
PHOTO_BLOCKED = "Zdjęcie tego zawodnika jest ograniczone i nie może być zapisane."
COUNTRY_BLOCKED = "Kraj tego zawodnika jest ograniczony i nie może być zapisany."


def current_state(global_player_id: int) -> dict[str, Any] | None:
    snap = snapshot_of(global_player_id)
    if snap is None:
        return None
    return {
        "player_id": int(global_player_id),
        "flags": snap["flags"],
        "has_birth_date": snap["has_birth_date"],
        "has_photo": snap["has_photo"] or _photo_file_exists(global_player_id),
        "country_set": snap["country_set"],
        "tournaments": snap["tournaments"],
    }


def parse_flag_payload(data: Any) -> tuple[dict[str, bool] | None, str | None]:
    if not isinstance(data, dict):
        return None, "Body must be a JSON object"
    unknown = sorted(set(data) - set(FLAGS))
    if unknown:
        return None, "Unknown fields"
    parsed: dict[str, bool] = {}
    for key, value in data.items():
        if not isinstance(value, bool):
            return None, "Flags must be booleans"
        parsed[key] = value
    return parsed, None


def set_flags(global_player_id: int, updates: dict[str, bool], account: dict) -> tuple[dict[str, Any], int]:
    if not player_exists(global_player_id):
        return {"error": "Player not found"}, 404
    current = flags_of(global_player_id)
    merged = {**current, **updates}
    photo_error = None
    commit_restriction_change(global_player_id, merged)
    if merged["photo"]:
        photo_error = _delete_photo_file(global_player_id)
    record(
        account,
        "admin.player_restrictions",
        None,
        {"player_id": int(global_player_id), "flags": {name: merged[name] for name in FLAGS}},
    )
    body = current_state(global_player_id) or {}
    if photo_error:
        body["photo_delete_error"] = photo_error
    return body, 200


def reapply_all(*, dry_run: bool = False) -> dict[str, Any]:
    ids = restricted_player_ids()
    if dry_run:
        return {"dry_run": True, "count": len(ids), "ids": ids}
    photo_failed: list[int] = []
    for gp_id in ids:
        flags = flags_of(gp_id)
        reapply_one(gp_id, flags)
        if flags["photo"] and _delete_photo_file(gp_id):
            photo_failed.append(gp_id)
    return {"dry_run": False, "count": len(ids), "ids": ids, "photo_delete_failed": photo_failed}


def blocked_admin_fields(global_player_id: int, data: dict[str, Any]) -> str | None:
    """Why this edit is refused. An empty value is fine: forms send every field."""
    flags = flags_of(global_player_id)
    if flags["birth_date"] and str(data.get("birth_date") or "").strip():
        return BIRTH_BLOCKED
    if flags["country"] and str(data.get("country") or "").strip():
        return COUNTRY_BLOCKED
    return None


def photo_blocked(global_player_id: int) -> str | None:
    return PHOTO_BLOCKED if flags_of(global_player_id)["photo"] else None


def strip_restricted_global_fields(global_player_id: int, data: dict[str, Any]) -> dict[str, Any]:
    flags = flags_of(global_player_id)
    cleaned = dict(data)
    if flags["birth_date"]:
        cleaned.pop("birth_date", None)
    if flags["country"]:
        cleaned.pop("country", None)
    return cleaned


def profile_hidden(global_player_id: int | None) -> bool:
    if not global_player_id:
        return False
    return flags_of(int(global_player_id))["profile_hidden"]


def attach_flags(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add the flags to global player payloads, with one query for the whole list."""
    found = flags_for([payload["id"] for payload in payloads])
    for payload in payloads:
        payload["restrictions"] = found[payload["id"]]
        payload["profile_hidden"] = payload["restrictions"]["profile_hidden"]
    return payloads


def _photo_path(global_player_id: int) -> str:
    data_dir = os.path.dirname(settings.database_path)
    return os.path.join(data_dir, "photos", f"{int(global_player_id)}.jpg")


def _photo_file_exists(global_player_id: int) -> bool:
    return os.path.exists(_photo_path(global_player_id))


def photo_is_restricted_file(filename: str) -> bool:
    name = os.path.basename(filename)
    if not name.endswith(".jpg"):
        return False
    stem = name[:-4]
    if not stem.isdigit():
        return False
    return flags_of(int(stem))["photo"]


def _delete_photo_file(global_player_id: int) -> str | None:
    path = _photo_path(global_player_id)
    if not os.path.exists(path):
        return None
    try:
        os.remove(path)
    except OSError:
        logger.error("player_restriction_photo_delete_failed", player_id=int(global_player_id))
        return "Nie udało się usunąć pliku zdjęcia. Ponów zapis ograniczeń."
    return None
