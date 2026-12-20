"""Read and write the auto-scheduler config for a tournament."""
import json
from typing import Any

from .connection import fetch_app_settings, upsert_app_settings
from .courts import fetch_courts_for_tournament


def _autoscheduler_settings_key(tournament_id: int) -> str:
    return f"autoscheduler:{int(tournament_id)}"

def get_autoscheduler_config(tournament_id: int) -> dict[str, Any]:
    """Return the auto-scheduler config for a tournament, merged over court-based defaults."""
    from ..services import auto_scheduler

    courts = fetch_courts_for_tournament(tournament_id)
    config = auto_scheduler.build_default_config(courts)
    # strict: saving merges over this, so defaults read from a failed query would replace the config
    stored = fetch_app_settings([_autoscheduler_settings_key(tournament_id)], strict=True).get(
        _autoscheduler_settings_key(tournament_id)
    )
    if stored:
        try:
            saved = json.loads(stored)
            if isinstance(saved, dict):
                config.update({k: v for k, v in saved.items() if v not in (None, "")})
                if isinstance(saved.get("slot_minutes"), dict):
                    merged_slots = dict(config.get("slot_minutes") or {})
                    merged_slots.update(saved["slot_minutes"])
                    config["slot_minutes"] = merged_slots
                if isinstance(saved.get("category_slot_minutes"), dict):
                    config["category_slot_minutes"] = saved["category_slot_minutes"]
                if isinstance(saved.get("category_courts"), dict):
                    config["category_courts"] = saved["category_courts"]
                if isinstance(saved.get("b1_court_ids"), list):
                    ids = [str(court_id).strip() for court_id in saved["b1_court_ids"] if str(court_id or "").strip()]
                    if ids:
                        config["b1_court_ids"] = ids
                        config["b1_court_id"] = ids[0]
        except (ValueError, TypeError):
            pass
    if not config.get("b1_court_ids") and config.get("b1_court_id"):
        config["b1_court_ids"] = [str(config["b1_court_id"])]
    # Always the tournament's current courts, never a list saved with an older config.
    defaults = auto_scheduler.build_default_config(courts)
    config["court_ids"] = defaults["court_ids"]
    known = set(defaults["court_ids"])
    b1_ids = [court_id for court_id in config.get("b1_court_ids") or [] if str(court_id) in known]
    config["b1_court_ids"] = b1_ids or defaults.get("b1_court_ids") or []
    config["b1_court_id"] = config["b1_court_ids"][0] if config["b1_court_ids"] else defaults.get("b1_court_id")
    category_courts = config.get("category_courts") or {}
    if any(str(court_id) not in known for court_id in category_courts.values() if court_id):
        config["category_courts"] = defaults.get("category_courts") or {}
    return config

def save_autoscheduler_config(tournament_id: int, config: dict[str, Any]) -> dict[str, Any]:
    """Persist the auto-scheduler config for a tournament."""
    from ..services import auto_scheduler

    current = get_autoscheduler_config(tournament_id)
    allowed = {
        "start_time", "end_time", "b1_court_id", "b1_court_ids", "category_courts",
        "slot_minutes", "rest_slots", "selective_plan",
    }
    for key in allowed:
        if key in config and config[key] not in (None, ""):
            current[key] = config[key]
    if isinstance(config.get("category_slot_minutes"), dict):
        merged = dict(current.get("category_slot_minutes") or {})
        for raw_key, raw_value in config["category_slot_minutes"].items():
            key = str(raw_key or "").strip()
            if not key:
                continue
            try:
                minutes = int(raw_value)
            except (TypeError, ValueError):
                continue
            if minutes <= 0:
                merged.pop(key, None)
            else:
                merged[key] = max(15, min(180, minutes))
        current["category_slot_minutes"] = merged
    if isinstance(config.get("slot_minutes"), dict):
        merged_slots = dict(current.get("slot_minutes") or {})
        merged_slots.update(config["slot_minutes"])
        current["slot_minutes"] = merged_slots
    if isinstance(current.get("b1_court_ids"), list):
        ids = [str(court_id).strip() for court_id in current["b1_court_ids"] if str(court_id or "").strip()]
        if ids:
            current = auto_scheduler.apply_b1_courts(current, ids)
        else:
            current["b1_court_ids"] = []
            current["b1_court_id"] = ""
    upsert_app_settings({_autoscheduler_settings_key(tournament_id): json.dumps(current)})
    return current
