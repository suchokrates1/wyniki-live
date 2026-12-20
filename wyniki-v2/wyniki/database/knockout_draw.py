"""Knockout slot builders, feed encoding, and placeholder names."""
import re
import sqlite3
from typing import Any

from .bracket_phase import _group_name_parts, _is_group_partition_name
from .phase_columns import round_kind


def _encode_feed(target: tuple | None) -> str | None:
    if not target:
        return None
    phase, position, side = target
    return f"{phase}|{int(position)}|{int(side)}"

def _decode_feed(value: str | None) -> tuple | None:
    if not value or "|" not in str(value):
        return None
    phase, position, side = str(value).rsplit("|", 2)
    return phase, int(position), int(side)

def _encode_feeds(slot: dict[str, Any]) -> dict[str, Any]:
    encoded = dict(slot)
    encoded["winner_to"] = _encode_feed(slot.get("winner_to"))
    encoded["loser_to"] = _encode_feed(slot.get("loser_to"))
    return encoded

def _is_knockout_placeholder_name(name: str | None) -> bool:
    """Detect generated placeholder labels that should be replaced by real players."""
    value = (name or "").strip()
    if not value:
        return True
    lowered = value.lower()
    if lowered.startswith(("zwycięzca pf", "przegrany pf")):
        return True
    if lowered.startswith(("zwycięzca:", "przegrany:")):
        return True
    if lowered.startswith(("winner sf", "loser sf")):
        return True
    if re.match(r"^\d+[A-Za-z]$", value):
        return True
    if re.match(r"^\d+\.\s+", value):
        return True
    return False

def _standing_placeholder(rank: int, group_name: str, category_prefix: str) -> str:
    """Stable standing placeholder, e.g. 1. B2 Mężczyźni or 1. B3 Men — Grupa A."""
    if _is_group_partition_name(group_name):
        prefix, suffix = _group_name_parts(group_name)
        category = (category_prefix or prefix or "").strip()
        label = (suffix or "").strip()
        last_token = label.split()[-1].upper() if label else ""
        if category and len(last_token) == 1 and last_token.isalpha():
            return f"{rank}. {category} — Grupa {last_token}"
        full_name = (group_name or "").strip()
        if full_name:
            return f"{rank}. {full_name}"
    prefix = (category_prefix or group_name or "").strip()
    return f"{rank}. {prefix}"

def _knockout_schedule_player_names(slot: sqlite3.Row) -> tuple[str, str]:
    """Return schedule-facing player names, using stable placeholders for pending finals."""
    player1_name = (slot["player1_name"] or "").strip()
    player2_name = (slot["player2_name"] or "").strip()
    phase_kind = round_kind(slot)

    if phase_kind == "final":
        return (
            player1_name or "Zwycięzca PF 1",
            player2_name or "Zwycięzca PF 2",
        )
    if phase_kind == "third_place":
        return (
            player1_name or "Przegrany PF 1",
            player2_name or "Przegrany PF 2",
        )
    return (player1_name, player2_name)

def _build_knockout_slots_for_category(category_prefix: str, ordered_groups: list[dict]) -> list[dict]:
    """Generate semifinal/final/placement slots for one category."""
    group_a = ordered_groups[0]["standings"]
    group_b = ordered_groups[1]["standings"]

    semifinal_phase = f"{category_prefix} — Półfinał" if category_prefix else "Półfinał"
    final_phase = f"{category_prefix} — Finał" if category_prefix else "Finał"
    third_phase = f"{category_prefix} — o 3. miejsce" if category_prefix else "o 3. miejsce"
    fifth_phase = f"{category_prefix} — o 5. miejsce" if category_prefix else "o 5. miejsce"
    seventh_phase = f"{category_prefix} — o 7. miejsce" if category_prefix else "o 7. miejsce"

    slots = [
        {
            "phase": semifinal_phase,
            "position": 1,
            "player1_name": group_a[0]["name"],
            "player2_name": group_b[1]["name"],
        },
        {
            "phase": semifinal_phase,
            "position": 2,
            "player1_name": group_b[0]["name"],
            "player2_name": group_a[1]["name"],
        },
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": None,
            "player2_name": None,
        },
        {
            "phase": third_phase,
            "position": 1,
            "player1_name": None,
            "player2_name": None,
        },
    ]

    if len(group_a) >= 3 and len(group_b) >= 3:
        slots.append(
            {
                "phase": fifth_phase,
                "position": 1,
                "player1_name": group_a[2]["name"],
                "player2_name": group_b[2]["name"],
            }
        )
    if len(group_a) >= 4 and len(group_b) >= 4:
        slots.append(
            {
                "phase": seventh_phase,
                "position": 1,
                "player1_name": group_a[3]["name"],
                "player2_name": group_b[3]["name"],
            }
        )
    return slots

def _build_single_group_final_slots(group_name: str, standings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate a direct final for one completed 3-player group."""
    if len(standings) < 2:
        return []
    final_phase = f"{group_name} — Finał" if group_name else "Finał"
    return [
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": standings[0]["name"],
            "player2_name": standings[1]["name"],
        }
    ]

def _build_provisional_single_group_final_slots(group_name: str, category_prefix: str) -> list[dict[str, Any]]:
    final_phase = f"{category_prefix} — Finał" if category_prefix else "Finał"
    return [
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": _standing_placeholder(1, group_name, category_prefix),
            "player2_name": _standing_placeholder(2, group_name, category_prefix),
        }
    ]

def _build_provisional_four_player_group_knockout_slots(
    group_name: str,
    category_prefix: str,
) -> list[dict[str, Any]]:
    final_phase = f"{category_prefix} — Finał" if category_prefix else "Finał"
    third_phase = f"{category_prefix} — o 3. miejsce" if category_prefix else "o 3. miejsce"
    return [
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": _standing_placeholder(1, group_name, category_prefix),
            "player2_name": _standing_placeholder(2, group_name, category_prefix),
        },
        {
            "phase": third_phase,
            "position": 1,
            "player1_name": _standing_placeholder(3, group_name, category_prefix),
            "player2_name": _standing_placeholder(4, group_name, category_prefix),
        },
    ]

def _build_provisional_knockout_slots_for_category(
    category_prefix: str,
    ordered_groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    group_a = ordered_groups[0]
    group_b = ordered_groups[1]
    group_a_name = str(group_a.get("name") or category_prefix)
    group_b_name = str(group_b.get("name") or category_prefix)
    player_count_a = len(group_a.get("standings") or [])
    player_count_b = len(group_b.get("standings") or [])

    semifinal_phase = f"{category_prefix} — Półfinał" if category_prefix else "Półfinał"
    final_phase = f"{category_prefix} — Finał" if category_prefix else "Finał"
    third_phase = f"{category_prefix} — o 3. miejsce" if category_prefix else "o 3. miejsce"
    fifth_phase = f"{category_prefix} — o 5. miejsce" if category_prefix else "o 5. miejsce"
    seventh_phase = f"{category_prefix} — o 7. miejsce" if category_prefix else "o 7. miejsce"

    slots = [
        {
            "phase": semifinal_phase,
            "position": 1,
            "player1_name": _standing_placeholder(1, group_a_name, category_prefix),
            "player2_name": _standing_placeholder(2, group_b_name, category_prefix),
        },
        {
            "phase": semifinal_phase,
            "position": 2,
            "player1_name": _standing_placeholder(1, group_b_name, category_prefix),
            "player2_name": _standing_placeholder(2, group_a_name, category_prefix),
        },
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": None,
            "player2_name": None,
        },
        {
            "phase": third_phase,
            "position": 1,
            "player1_name": None,
            "player2_name": None,
        },
    ]

    if player_count_a >= 3 and player_count_b >= 3:
        slots.append(
            {
                "phase": fifth_phase,
                "position": 1,
                "player1_name": _standing_placeholder(3, group_a_name, category_prefix),
                "player2_name": _standing_placeholder(3, group_b_name, category_prefix),
            }
        )
    if player_count_a >= 4 and player_count_b >= 4:
        slots.append(
            {
                "phase": seventh_phase,
                "position": 1,
                "player1_name": _standing_placeholder(4, group_a_name, category_prefix),
                "player2_name": _standing_placeholder(4, group_b_name, category_prefix),
            }
        )
    return slots

def _build_four_player_group_knockout_slots(group_name: str, standings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate a direct final and 3rd-place match for one 4-player group.

    Semifinals are only used when a category has two groups (A/B); a single group of
    four plays 1st vs 2nd for the title and 3rd vs 4th for bronze.
    """
    if len(standings) < 4:
        return _build_single_group_final_slots(group_name, standings)
    final_phase = f"{group_name} — Finał" if group_name else "Finał"
    third_phase = f"{group_name} — o 3. miejsce" if group_name else "o 3. miejsce"
    return [
        {
            "phase": final_phase,
            "position": 1,
            "player1_name": standings[0]["name"],
            "player2_name": standings[1]["name"],
        },
        {
            "phase": third_phase,
            "position": 1,
            "player1_name": standings[2]["name"],
            "player2_name": standings[3]["name"],
        },
    ]
