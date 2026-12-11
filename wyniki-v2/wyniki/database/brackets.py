"""Database access layer submodule."""
import json
import re
import sqlite3
from typing import Any

from ..config import logger
from ..services.phase_codes import GROUP_PHASE, GROUP_REMATCH_PHASE, is_group_play
from .phase_columns import group_stage, label_partition, refresh_phase_codes, round_kind, row_is_round
from .tournament_time import tournament_result_window_closed
from .knockout_rematch import attach_knockout_stale, plan_knockout_refresh
from .knockout_slot_lookup import (
    category_labels,
    find_knockout_slot,
    knockout_partitions,
    slot_category_id,
    slot_partition,
)

from .bracket_players import bracket_player_directory
from .entrant_reads import (
    _as_id, decided_knockout_slot, group_matches, group_members, knockout_slot_for,
    match_sides, missing_ids, slot_side, winning_side,
)
from .entry_lists import categories_awaiting_draw
from .tournament_titles import title_fields_with
from .connection import db_conn, fetch_app_settings
from .write_conn import join_conn
from ..services.draw_builder import (
    build_cross_draw,
    build_direct_draw,
    build_group_draws,
    build_table_final,
)
from ..services.place_group_draw import build_place_group_slots
from ..services.match_result import winner_by_sets
from ..services.teams import (
    DEFAULT_PLAY_FORMAT,
    PLAY_FORMAT_GROUPS_KNOCKOUT,
    PLAY_FORMAT_KNOCKOUT,
    normalize_play_format,
)
from .bracket_standings import (
    _build_set_detail,
    _compute_standings,
    _format_set_score,
    _is_empty_set,
    _is_stb as _is_stb,
    _winner_from_set_details,
)

def detect_bracket_context(
    player1_name: str, player2_name: str, tournament_id: int,
    entrant1_id: int | None = None, entrant2_id: int | None = None,
) -> dict[str, Any]:
    """Which group or phase a match belongs to.

    The two entrant ids decide. A match with none is not placed: the names are only
    what was typed, and two people in one category can share a surname.
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            side1, side2 = _as_id(entrant1_id), _as_id(entrant2_id)
            if not side1 or not side2 or side1 == side2:
                missing_ids("bracket_phase", tournament_id=tournament_id, player1=player1_name, player2=player2_name)
                return {"group_id": None, "phase": None, "warning": "no_bracket"}

            refresh_phase_codes(cursor, ("tournament_schedule", "bracket_knockout"))
            # Plain group is the default. A label the parser cannot read has no stage and still counts.
            not_plain_group = "(stage IS NULL OR NOT (stage = 'group' AND draw = 'main' AND round IS NULL))"

            def _find_explicit_phase(table_name: str) -> str | None:
                cursor.execute(
                    f"""
                    SELECT phase
                    FROM {table_name}
                    WHERE tournament_id = ?
                      AND phase IS NOT NULL
                      AND TRIM(phase) != ''
                      AND {not_plain_group}
                      AND ((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?))
                    ORDER BY id DESC LIMIT 1
                    """,
                    (tournament_id, side1, side2, side2, side1),
                )
                row = cursor.fetchone()
                return row["phase"] if row else None

            scheduled_phase = _find_explicit_phase("tournament_schedule")
            if scheduled_phase:
                return {"group_id": None, "phase": scheduled_phase, "warning": None}

            # Prefer explicit knockout slots over shared group membership so
            # same-group finals are not misclassified as group matches.
            knockout_phase = _find_explicit_phase("bracket_knockout")
            if knockout_phase:
                return {"group_id": None, "phase": knockout_phase, "warning": None}

            def _groups_of(entrant: int) -> set[int]:
                cursor.execute(
                    """
                    SELECT gp.group_id FROM bracket_group_players gp
                    JOIN bracket_groups bg ON bg.id = gp.group_id
                    WHERE bg.tournament_id = ? AND gp.entrant_id = ?
                    """,
                    (tournament_id, entrant),
                )
                return {int(row[0]) for row in cursor.fetchall()}

            groups1, groups2 = _groups_of(side1), _groups_of(side2)
            if groups1 and groups2:
                shared = groups1 & groups2
                if shared:
                    return {"group_id": min(shared), "phase": GROUP_PHASE, "warning": None}
                return {"group_id": None, "phase": "Pucharowa", "warning": "different_groups"}
            return {"group_id": None, "phase": None, "warning": "no_bracket"}

    except Exception as e:
        logger.error("detect_bracket_context_error", error=str(e))
        return {"group_id": None, "phase": None, "warning": None}

def _group_name_parts(value: str | None) -> tuple[str, str]:
    """Category prefix and the rest of a group name, split on the last em dash.

    ``B1 Men — Grupa A`` keeps the category in the prefix. This is the group's own
    name, not a phase: phase reads go through the stage, draw and round columns.
    """
    label = (value or "").strip()
    if not label:
        return "", ""
    if " — " not in label:
        return "", label
    prefix, suffix = label.rsplit(" — ", 1)
    return prefix.strip(), suffix.strip()

_GROUP_REMATCH_PHASE_MARKERS = (
    "rewanż",
    "rematch",
    "rückspiel",
    "revanch",
    "ritorno",
    "revancha",
    "replay",
    "dogryw",
)

def normalize_group_stage_phase(phase: str | None) -> str:
    """Map localized schedule/result labels to canonical group-stage phases."""
    value = (phase or "").strip()
    if not value:
        return GROUP_PHASE
    if value in {GROUP_PHASE, GROUP_REMATCH_PHASE}:
        return value
    lowered = value.casefold()
    if lowered == GROUP_REMATCH_PHASE.casefold():
        return GROUP_REMATCH_PHASE
    if any(marker in lowered for marker in _GROUP_REMATCH_PHASE_MARKERS):
        return GROUP_REMATCH_PHASE
    return GROUP_PHASE

def is_group_stage_phase(phase: str | None) -> bool:
    """Return True for regular or rematch group-stage phases (read by the phase parser)."""
    return is_group_play(phase)

def is_knockout_stage_phase(phase: str | None) -> bool:
    """Return True for knockout-style phases (final, semifinal, bronze, etc.)."""
    value = (phase or "").strip()
    if not value or is_group_stage_phase(value):
        return False
    return True

def expected_group_matches_count(tournament_id: int, group_id: int, player_count: int) -> int:
    with db_conn() as conn:
        return _expected_group_matches_count(conn.cursor(), tournament_id, group_id, player_count)

def count_finished_group_matches(tournament_id: int, group_id: int) -> int:
    with db_conn() as conn:
        return _count_finished_group_matches(conn.cursor(), tournament_id, group_id)

def count_group_knockout_progress(tournament_id: int, group_name: str) -> tuple[int, int]:
    """Return (expected, finished) knockout slots belonging to one group label."""
    label = str(group_name or "").strip()
    if not label:
        return 0, 0
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT phase, winner_name FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        )
        expected = 0
        finished = 0
        prefix = f"{label} — "
        for row in cursor.fetchall():
            phase = str(row["phase"] or "")
            if phase != label and not phase.startswith(prefix):
                continue
            expected += 1
            if row["winner_name"]:
                finished += 1
        return expected, finished


def compute_groups_progress(tournament_id: int, groups: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
    """Compute (expected, finished) match counts for all groups on a single SQLite connection."""
    if not groups:
        return {}
    with db_conn() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT phase, winner_name FROM bracket_knockout WHERE tournament_id = ?",
            (tournament_id,),
        )
        ko_rows = cursor.fetchall()

        cursor.execute(
            f"""
            SELECT bracket_group_id, COUNT(*) AS count
            FROM tournament_schedule
            WHERE tournament_id = ?
              AND bracket_group_id IS NOT NULL
              AND {group_stage(cursor, "tournament_schedule")}
            GROUP BY bracket_group_id
            """,
            (tournament_id,),
        )
        scheduled_by_group = {int(r["bracket_group_id"]): int(r["count"] or 0) for r in cursor.fetchall()}

        group_ids = [int(g["id"]) for g in groups]
        placeholders = ",".join("?" for _ in group_ids)
        cursor.execute(
            f"SELECT group_id, entrant_id FROM bracket_group_players WHERE group_id IN ({placeholders})",
            group_ids,
        )
        members_by_group: dict[int, set[int]] = {gid: set() for gid in group_ids}
        for row in cursor.fetchall():
            if row["entrant_id"]:
                members_by_group[int(row["group_id"])].add(int(row["entrant_id"]))

        cursor.execute(
            f"""
            SELECT id, entrant1_id, entrant2_id, bracket_group_id
            FROM matches
            WHERE tournament_id = ?
              AND status = 'finished'
              AND COALESCE(finish_reason, 'normal') != 'test'
              AND {group_stage(cursor, "matches")}
            """,
            (tournament_id,),
        )
        finished_matches = cursor.fetchall()

    out: dict[int, tuple[int, int]] = {}
    for group in groups:
        gid = int(group["id"])
        play_format = normalize_play_format(group.get("play_format"))
        if play_format == PLAY_FORMAT_KNOCKOUT:
            label = str(group.get("name") or "").strip()
            if not label:
                out[gid] = (0, 0)
                continue
            prefix = f"{label} — "
            exp = fin = 0
            for row in ko_rows:
                phase = str(row["phase"] or "")
                if phase == label or phase.startswith(prefix):
                    exp += 1
                    if row["winner_name"]:
                        fin += 1
            out[gid] = (exp, fin)
            continue

        player_count = len(group.get("players") or [])
        if player_count < 2:
            expected = 0
        else:
            scheduled = scheduled_by_group.get(gid, 0)
            expected_rr = player_count * (player_count - 1) // 2
            if scheduled > expected_rr > 0:
                expected = expected_rr
            elif scheduled > 0:
                expected = scheduled
            else:
                expected = expected_rr

        members = members_by_group.get(gid, set())
        counted_ids: set[int] = set()
        for row in finished_matches:
            bgid = row["bracket_group_id"]
            linked = bgid not in (None, "", 0) and int(bgid) == gid
            inferred = _match_entrants_in_group(row["entrant1_id"], row["entrant2_id"], members) if bgid in (None, "", 0) else False
            if linked or inferred:
                counted_ids.add(int(row["id"]))
        out[gid] = (expected, len(counted_ids))
    return out

def _group_sort_key(name: str) -> tuple[int, str]:
    """Sort groups so A/B stay in a stable order inside a category."""
    _, suffix = _group_name_parts(name)
    label = (suffix or name or "").strip()
    last_token = label.split()[-1].upper() if label else ""
    if len(last_token) == 1 and last_token.isalpha():
        return (0, last_token)
    return (1, label.lower())

def _is_group_partition_name(name: str) -> bool:
    """Return True when a group label is one partition of a wider A/B category."""
    prefix, suffix = _group_name_parts(name)
    if not prefix or not suffix:
        return False
    label = suffix.strip()
    if not label:
        return False
    last_token = label.split()[-1].upper()
    return label.casefold().startswith("grupa ") or (len(last_token) == 1 and last_token.isalpha())

def _knockout_bucket_key(group_name: str) -> tuple[str, str]:
    """Group standings into either one single-group final or a shared A/B bracket."""
    name = (group_name or "").strip()
    prefix, _ = _group_name_parts(name)
    if _is_group_partition_name(name):
        return ("multi", prefix)
    return ("single", name)

def _group_play_format(group: dict[str, Any] | None) -> str:
    return normalize_play_format((group or {}).get("play_format"))


def _group_competitor_names(group: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for item in group.get("players") or []:
        if isinstance(item, dict):
            label = str(item.get("name") or item.get("player_name") or "").strip()
        else:
            label = str(item or "").strip()
        if label and label not in names:
            names.append(label)
    if names:
        return names
    for standing in group.get("standings") or []:
        label = str((standing or {}).get("name") or "").strip()
        if label and label not in names:
            names.append(label)
    return names


def _iter_knockout_units(bracket_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split groups into independent knockout generation units based on play_format."""
    buckets: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for group in bracket_groups:
        name = str(group.get("name") or "").strip()
        if not name:
            continue
        buckets.setdefault(_knockout_bucket_key(name), []).append(group)

    units: list[dict[str, Any]] = []
    for (bucket_kind, bucket_name), bucket_groups in buckets.items():
        ordered = sorted(bucket_groups, key=lambda group: _group_sort_key(str(group.get("name") or "")))
        groups_knockout = [group for group in ordered if _group_play_format(group) == PLAY_FORMAT_GROUPS_KNOCKOUT]
        knockout_only = [group for group in ordered if _group_play_format(group) == PLAY_FORMAT_KNOCKOUT]
        if (
            bucket_kind == "multi"
            and len(ordered) == 2
            and len(groups_knockout) == 2
        ):
            units.append({"type": "cross", "label": bucket_name, "groups": groups_knockout})
        elif (
            bucket_kind == "multi"
            and len(ordered) >= 3
            and len(groups_knockout) == len(ordered)
        ):
            units.append({"type": "group_draw", "label": bucket_name, "groups": groups_knockout})
        else:
            for group in groups_knockout:
                units.append({"type": "single_table", "label": str(group.get("name") or bucket_name), "groups": [group]})
        for group in knockout_only:
            units.append({"type": "direct_pool", "label": str(group.get("name") or bucket_name), "groups": [group]})
    for unit in units:
        unit["category_id"] = next(
            (group.get("tournament_category_id") for group in unit["groups"] if group.get("tournament_category_id")),
            None,
        )
    return units


KNOCKOUT_UNIT_FORMAT = {"single_table": "table", "cross": "cross", "group_draw": "main", "direct_pool": "direct"}


def knockout_formats_settings_key(tournament_id: int) -> str:
    return f"knockout_formats:{int(tournament_id)}"


def load_knockout_formats(tournament_id: int | None) -> dict[str, dict[str, Any]]:
    """Knockout format chosen per category ({category_id: config}); empty when never set."""
    if not tournament_id:
        return {}
    key = knockout_formats_settings_key(tournament_id)
    # strict: the draw is generated from these, and "never set" would build the default format
    raw = fetch_app_settings([key], strict=True).get(key)
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _unit_draw_groups(unit: dict[str, Any], *, complete: bool, counts: dict[str, int], label: str) -> list[dict[str, Any]]:
    """Each group with its finishing order: real names once play is over, else "1. B2 Men — Grupa A"."""
    draw_groups = []
    for group in unit.get("groups") or []:
        group_name = str(group.get("name") or "")
        standings = group.get("standings") or []
        size = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
        if complete and len(standings) >= size:
            ranking = [str(row.get("name") or "") for row in standings]
        else:
            ranking = [_standing_placeholder(rank, group_name, label) for rank in range(1, size + 1)]
        draw_groups.append({"name": group_name, "ranking": ranking})
    return draw_groups


def _formatted_unit_slots(
    unit: dict[str, Any],
    config: dict[str, Any],
    *,
    complete: bool,
    counts: dict[str, int],
) -> list[dict[str, Any]] | None:
    """Slots for a unit whose category has a chosen format; None when it does not fit the unit."""
    fmt = str(config.get("format") or "")
    label = str(unit.get("label") or "")
    if fmt == "none":
        return []
    if fmt == "place_groups":
        if str(unit.get("type") or "") != "group_draw":
            return None
        draw_groups = _unit_draw_groups(unit, complete=complete, counts=counts, label=label)
        return [_encode_feeds(slot) for slot in build_place_group_slots(label, draw_groups)]
    if fmt != KNOCKOUT_UNIT_FORMAT.get(str(unit.get("type") or "")):
        return None
    places = str(config.get("places") or ("third" if fmt in ("table", "direct") else "all"))
    swaps = config.get("swaps") or {}
    if fmt == "direct":
        names = _group_competitor_names((unit.get("groups") or [{}])[0])
        slots = build_direct_draw(label, names, places=places, swaps=swaps.get("main"))
    else:
        draw_groups = _unit_draw_groups(unit, complete=complete, counts=counts, label=label)
        if fmt == "table":
            slots = build_table_final(label, draw_groups[0]["ranking"] if draw_groups else [], places=places)
        elif fmt == "cross":
            slots = build_cross_draw(label, draw_groups, places=places, swaps=swaps.get("main"))
        else:
            slots = build_group_draws(
                label,
                draw_groups,
                qualifiers=max(1, int(config.get("qualifiers") or 2)),
                places=places,
                consolation=bool(config.get("consolation", True)),
                swaps=swaps,
            )
    return [_encode_feeds(slot) for slot in slots]


def _slots_for_knockout_unit(
    unit: dict[str, Any],
    *,
    complete: bool,
    player_count_by_name: dict[str, int] | None = None,
    formats: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    counts = player_count_by_name or {}
    config = (formats or {}).get(str(unit.get("category_id"))) if unit.get("category_id") else None
    if config:
        formatted = _formatted_unit_slots(unit, config, complete=complete, counts=counts)
        if formatted is not None:
            return formatted
    unit_type = unit.get("type")
    label = str(unit.get("label") or "")
    groups = unit.get("groups") or []
    if unit_type == "cross":
        if len(groups) < 2:
            return []
        first = groups[0].get("standings") or []
        second = groups[1].get("standings") or []
        if complete:
            if len(first) < 2 or len(second) < 2:
                return []
            return _build_knockout_slots_for_category(label, groups)
        if len(first) < 2 or len(second) < 2:
            return []
        return _build_provisional_knockout_slots_for_category(label, groups)

    if unit_type == "direct_pool":
        # Seeding order = member order; matches waiting for a result carry "Zwycięzca: …"
        # names, so every round is on the schedule from the start.
        names = _group_competitor_names(groups[0] if groups else {})
        return [_encode_feeds(slot) for slot in build_direct_draw(label, names)]

    if unit_type == "group_draw":
        # Vilnius 2026 format: top two of each group in the main draw, the rest in consolation.
        draw_groups = []
        for group in groups:
            group_name = str(group.get("name") or "")
            standings = group.get("standings") or []
            size = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
            if complete and len(standings) >= size:
                ranking = [str(row.get("name") or "") for row in standings]
            else:
                ranking = [_standing_placeholder(rank, group_name, label) for rank in range(1, size + 1)]
            draw_groups.append({"name": group_name, "ranking": ranking})
        return [_encode_feeds(slot) for slot in build_group_draws(label, draw_groups)]

    if unit_type != "single_table" or not groups:
        return []
    group = groups[0]
    standings = group.get("standings") or []
    group_name = str(group.get("name") or label)
    player_count = counts.get(group_name) or len(standings) or len(_group_competitor_names(group))
    if player_count >= 4 or len(standings) >= 4:
        top_four = standings[:4] if len(standings) >= 4 else standings
        if complete and len(top_four) >= 4:
            return _build_four_player_group_knockout_slots(label, top_four)
        return _build_provisional_four_player_group_knockout_slots(group_name, label)
    if player_count == 3 or len(standings) == 3:
        if complete:
            return _build_single_group_final_slots(label, standings)
        return _build_provisional_single_group_final_slots(group_name, label)
    return []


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


def _unit_group_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    unit: dict[str, Any],
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> bool:
    if unit.get("type") == "direct_pool":
        return len(_group_competitor_names((unit.get("groups") or [{}])[0])) >= 2
    return _bucket_groups_play_complete(
        cursor,
        tournament_id,
        unit.get("groups") or [],
        group_id_by_name,
        player_count_by_name,
    )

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

def _is_group_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
    player_count: int,
) -> bool:
    if player_count < 2:
        return True
    expected = _expected_group_matches_count(cursor, tournament_id, group_id, player_count)
    return _count_finished_group_matches(cursor, tournament_id, group_id) >= expected

def _bucket_groups_play_complete(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    ordered_groups: list[dict[str, Any]],
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> bool:
    for group in ordered_groups:
        name = str(group.get("name") or "").strip()
        group_id = group_id_by_name.get(name)
        if not group_id:
            return False
        player_count = player_count_by_name.get(name) or len(group.get("standings") or [])
        if not _is_group_play_complete(cursor, tournament_id, group_id, player_count):
            return False
    return True

def _expected_group_matches_count(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
    player_count: int,
) -> int:
    """Count scheduled group-stage matches for one bracket group."""
    cursor.execute("SELECT play_format FROM bracket_groups WHERE id = ?", (group_id,))
    row = cursor.fetchone()
    if row and normalize_play_format(row["play_format"] if "play_format" in row.keys() else None) == PLAY_FORMAT_KNOCKOUT:
        return 0
    if player_count < 2:
        return 0
    cursor.execute(
        f"""
        SELECT COALESCE(round, '') AS leg, COUNT(*) AS count
        FROM tournament_schedule
        WHERE tournament_id = ?
          AND bracket_group_id = ?
          AND {group_stage(cursor, "tournament_schedule")}
        GROUP BY leg
        """,
        (tournament_id, group_id),
    )
    scheduled = {row["leg"]: int(row["count"] or 0) for row in cursor.fetchall()}
    expected_rr = player_count * (player_count - 1) // 2
    # Each round-robin (the first and a rematch) counts at most once over: duplicated plan
    # rows must not hold the group open. A rematch round counts too, so the knockout waits for it.
    first = min(scheduled.get("", 0), expected_rr) or expected_rr
    return first + min(scheduled.get("RM", 0), expected_rr)

def _match_entrants_in_group(first: Any, second: Any, members: set[int]) -> bool:
    """Both sides of a match are members of the group. Names are not consulted."""
    left, right = _as_id(first), _as_id(second)
    return bool(left and right and left != right and left in members and right in members)


def _count_finished_group_matches(
    cursor: sqlite3.Cursor,
    tournament_id: int,
    group_id: int,
) -> int:
    """Count finished group-stage matches for a group.

    A match with no group id still counts when both entrants are in the group.
    A test match does not. The match row is the result.
    """
    cursor.execute(
        "SELECT entrant_id FROM bracket_group_players WHERE group_id = ? AND entrant_id IS NOT NULL",
        (group_id,),
    )
    members = {int(row[0]) for row in cursor.fetchall()}
    counted_match_ids: set[int] = set()
    cursor.execute(
        f"""
        SELECT id, entrant1_id, entrant2_id, bracket_group_id
        FROM matches
        WHERE tournament_id = ?
          AND status = 'finished'
          AND COALESCE(finish_reason, 'normal') != 'test'
          AND {group_stage(cursor, "matches")}
        """,
        (tournament_id,),
    )
    for row in cursor.fetchall():
        bracket_group_id = row["bracket_group_id"]
        linked = bracket_group_id not in (None, "", 0) and int(bracket_group_id) == int(group_id)
        inferred = bracket_group_id in (None, "", 0) and _match_entrants_in_group(
            row["entrant1_id"], row["entrant2_id"], members,
        )
        if linked or inferred:
            counted_match_ids.add(int(row["id"]))
    return len(counted_match_ids)

def _assign_knockout_slot_player(cursor, slot: sqlite3.Row, side: int, player_name: str) -> None:
    """Write a player into the requested side if the slot is empty or placeholder-only."""
    column = "player1_name" if side == 1 else "player2_name"
    current_value = slot[column]
    if current_value and not _is_knockout_placeholder_name(current_value):
        return
    cursor.execute(f"UPDATE bracket_knockout SET {column} = ? WHERE id = ?", (player_name, slot["id"]))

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

def _compute_provisional_knockout_slots_from_bracket(
    bracket_groups: list[dict[str, Any]],
    *,
    tournament_id: int,
    group_id_by_name: dict[str, int],
    player_count_by_name: dict[str, int],
) -> dict[str, Any]:
    """Build knockout slots with standing placeholders until group play is finished."""
    slots: list[dict[str, Any]] = []
    units = _iter_knockout_units(bracket_groups)
    formats = load_knockout_formats(tournament_id)
    completeness: dict[int, bool] = {}
    if tournament_id:
        with db_conn() as conn:
            cursor = conn.cursor()
            for index, unit in enumerate(units):
                completeness[index] = _unit_group_play_complete(
                    cursor,
                    tournament_id,
                    unit,
                    group_id_by_name,
                    player_count_by_name,
                )
    for index, unit in enumerate(units):
        if unit.get("type") == "cross":
            ordered_groups = unit.get("groups") or []
            if len(ordered_groups) != 2:
                continue
            first_group = ordered_groups[0].get("standings") or []
            second_group = ordered_groups[1].get("standings") or []
            if len(first_group) < 2 or len(second_group) < 2:
                continue
        slots.extend(_remember_category(unit, _slots_for_knockout_unit(
            unit,
            complete=completeness.get(index, False),
            player_count_by_name=player_count_by_name,
            formats=formats,
        )))

    if not slots:
        return {"error": "Need at least one eligible category for knockout generation"}
    return {"status": "ok", "knockout": slots}

def seed_knockout_rematch_for_groups(
    tournament_id: int,
    bracket_group_ids: list[int],
    *,
    schedule_day: str | None = None,
) -> dict[str, Any]:
    """Backward-compatible alias for group-stage rematch generation."""
    return ensure_group_rematch_schedule_entries(
        tournament_id,
        bracket_group_ids,
        schedule_day=schedule_day,
    )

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

def _compute_knockout_slots_from_bracket(bracket_groups: list[dict[str, Any]]) -> dict[str, Any]:
    """Build the expected knockout slots for every eligible category in one tournament."""
    slots: list[dict[str, Any]] = []
    player_count_by_name = {
        str(group.get("name") or ""): len(group.get("standings") or []) or len(_group_competitor_names(group))
        for group in bracket_groups
    }
    for unit in _iter_knockout_units(bracket_groups):
        if unit.get("type") == "cross":
            ordered_groups = unit.get("groups") or []
            if len(ordered_groups) != 2:
                continue
            first_group = ordered_groups[0].get("standings") or []
            second_group = ordered_groups[1].get("standings") or []
            if len(first_group) < 2 or len(second_group) < 2:
                return {"error": f"Category needs at least 2 players per group: {unit.get('label')}"}
        slots.extend(_remember_category(unit, _slots_for_knockout_unit(
            unit,
            complete=True,
            player_count_by_name=player_count_by_name,
        )))

    if not slots:
        return {"error": "Need at least one eligible category for knockout generation"}
    return {"status": "ok", "knockout": slots}

def seed_provisional_knockout_from_groups(
    tournament_id: int,
    *,
    schedule_day: str | None = None,
) -> dict[str, Any]:
    """Build or refresh knockout slots with standing placeholders until group play ends."""
    db_groups = fetch_bracket_groups(tournament_id)
    if not db_groups:
        return {"status": "skipped", "reason": "no_groups"}

    group_id_by_name = {str(group.get("name") or ""): int(group["id"]) for group in db_groups if group.get("id")}
    player_count_by_name = {
        str(group.get("name") or ""): len(group.get("players") or [])
        for group in db_groups
    }

    bracket = get_full_bracket(tournament_id)
    if bracket.get("error"):
        return {"status": "error", "error": bracket["error"]}

    generated = _compute_provisional_knockout_slots_from_bracket(
        _annotate_groups_with_stored_format(bracket.get("groups", []), db_groups),
        tournament_id=tournament_id,
        group_id_by_name=group_id_by_name,
        player_count_by_name=player_count_by_name,
    )
    if generated.get("error"):
        return {"status": "error", **generated}

    slots = generated.get("knockout", [])
    if not slots:
        return {"status": "skipped", "reason": "no_eligible_categories"}

    return _merge_bracket_knockout_slots(
        tournament_id,
        slots,
        schedule_day=schedule_day,
        replace_unfinished_players=True,
    )

def _remember_category(unit: dict[str, Any], slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Carry the unit's category id on each slot, so lookup uses that id."""
    raw = unit.get("category_id")
    if isinstance(raw, bool) or not isinstance(raw, int | str) or raw in ("", 0):
        return slots
    category_id = int(raw)
    for slot in slots:
        slot["category_id"] = category_id
    return slots


def _merge_bracket_knockout_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    schedule_day: str | None = None,
    replace_unfinished_players: bool = False,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Insert missing knockout slots and fill empty names without overwriting a result.

    An existing slot is the row with the same category, draw, round, position and group.
    A group that already has a knockout row does not gain further rounds here;
    only a matching slot can receive a name it does not have yet. The stored phase
    text is left as it is.
    """
    inserted = 0
    updated = 0
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            refresh_phase_codes(cursor, ("bracket_knockout",))
            labels = category_labels(cursor, tournament_id)
            partitions = knockout_partitions(cursor, tournament_id, labels)
            taken: set[int] = set()
            for slot in slots:
                phase = str(slot.get("phase") or "").strip()
                position = int(slot.get("position") or 1)
                if not phase:
                    continue

                existing = find_knockout_slot(cursor, tournament_id, slot, labels, taken)
                if not existing:
                    category_id = slot_category_id(slot, labels)
                    part = slot_partition(phase, labels, category_id)
                    # A group that already has a knockout row does not gain further rounds.
                    # Another group's final is its own slot.
                    if part is not None and part in partitions:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO bracket_knockout (
                            tournament_id, phase, position, player1_name, player2_name, winner_name, score_summary,
                            winner_to, loser_to
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            tournament_id,
                            phase,
                            position,
                            slot.get("player1_name"),
                            slot.get("player2_name"),
                            slot.get("winner_name"),
                            slot.get("score_summary"),
                            slot.get("winner_to"),
                            slot.get("loser_to"),
                        ),
                    )
                    inserted += 1
                    continue

                taken.add(int(existing["id"]))
                assignments: list[str] = []
                values: list[Any] = []
                for field in ("player1_name", "player2_name"):
                    new_value = slot.get(field)
                    current_value = existing[field]
                    can_replace = (
                        replace_unfinished_players
                        and not existing["winner_name"]
                        and new_value is not None
                    )
                    if new_value and (
                        can_replace
                        or not current_value
                        or _is_knockout_placeholder_name(current_value)
                    ):
                        assignments.append(f"{field} = ?")
                        values.append(new_value)
                for field in ("winner_to", "loser_to"):
                    if slot.get(field) and slot.get(field) != existing[field]:
                        assignments.append(f"{field} = ?")
                        values.append(slot.get(field))
                if slot.get("winner_name") and not existing["winner_name"]:
                    assignments.append("winner_name = ?")
                    values.append(slot.get("winner_name"))
                if slot.get("score_summary") and not existing["score_summary"]:
                    assignments.append("score_summary = ?")
                    values.append(slot.get("score_summary"))
                if assignments:
                    cursor.execute(
                        f"UPDATE bracket_knockout SET {', '.join(assignments)} WHERE id = ?",
                        (*values, existing["id"]),
                    )
                    updated += 1
            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, schedule_day=schedule_day, conn=shared)
        return {"status": "ok", "inserted": inserted, "updated": updated, "knockout": slots}
    except Exception as e:
        if not owns:
            raise
        logger.error("merge_bracket_knockout_error", error=str(e), tournament_id=tournament_id)
        return {"error": str(e)}

def _annotate_groups_with_stored_format(
    bracket_groups: list[dict[str, Any]],
    stored_groups: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_name = {str(group.get("name") or ""): group for group in stored_groups}
    annotated: list[dict[str, Any]] = []
    for group in bracket_groups:
        stored = by_name.get(str(group.get("name") or "")) or {}
        merged = dict(group)
        merged["play_format"] = stored.get("play_format") or group.get("play_format")
        if stored.get("tournament_category_id") is not None:
            merged["tournament_category_id"] = stored["tournament_category_id"]
        if stored.get("id") is not None:
            merged["id"] = stored["id"]
        if stored.get("players") and not merged.get("players"):
            merged["players"] = stored["players"]
        annotated.append(merged)
    return annotated


def maybe_generate_knockout_from_completed_groups(
    tournament_id: int,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Generate knockout for every ready group/pair; do not wait for the whole tournament.

    When a rematch leg is added after that draw already exists, the same generator fills
    the slots again once every leg is complete — unless a knockout match of the category
    has already started, in which case the draw is left alone and the result says so.
    A tournament whose end date is more than a week ago is left alone: the default
    format must not invent a final for a round robin that never had a knockout.
    """
    if tournament_result_window_closed(tournament_id):
        return {"status": "skipped", "reason": "tournament_over"}

    groups = fetch_bracket_groups(tournament_id)
    if not groups:
        return {"status": "skipped", "reason": "no_groups"}

    # The standings read recodes rows so the SELECT can see them. On a caller's
    # connection those recodes would commit with the match. Roll them back, as
    # this read's own connection used to close without a commit. The draw written
    # below is the part that stays.
    if conn is not None:
        conn.execute("SAVEPOINT office_bracket_read")
    try:
        bracket = get_full_bracket(tournament_id, conn=conn)
        if bracket.get("error"):
            return {"status": "error", "error": bracket["error"]}
        groups_data = _annotate_groups_with_stored_format(bracket.get("groups") or [], groups)
        group_id_by_name = {str(group.get("name") or ""): int(group["id"]) for group in groups if group.get("id")}
        player_count_by_name = {
            str(group.get("name") or ""): len(group.get("players") or [])
            for group in groups
        }

        ready_units: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        formats = load_knockout_formats(tournament_id)
        pending_units = 0
        eligible_units = 0
        keep: list[dict[str, Any]] = []
        rebuild: list[dict[str, Any]] = []
        stale: list[dict[str, Any]] = []
        with join_conn(conn) as held:
            cursor = held.cursor()
            for unit in _iter_knockout_units(groups_data):
                eligible_units += 1
                if not _unit_group_play_complete(
                    cursor,
                    tournament_id,
                    unit,
                    group_id_by_name,
                    player_count_by_name,
                ):
                    pending_units += 1
                    continue
                slots = _remember_category(unit, _slots_for_knockout_unit(
                    unit,
                    complete=True,
                    player_count_by_name=player_count_by_name,
                    formats=formats,
                ))
                if slots:
                    ready_units.append((unit, slots))
            if ready_units:
                keep, rebuild, stale = plan_knockout_refresh(cursor, tournament_id, ready_units)
    finally:
        if conn is not None:
            conn.execute("ROLLBACK TO office_bracket_read")
            conn.execute("RELEASE office_bracket_read")

    if not eligible_units:
        return {"status": "skipped", "reason": "no_eligible_categories"}
    if not ready_units:
        return {
            "status": "pending",
            "reason": "group_stage_incomplete",
            "pending_units": pending_units,
        }

    merged = _merge_saved_slots(tournament_id, keep, replace=False, conn=conn)
    if merged.get("error"):
        return attach_knockout_stale(merged, stale)
    rebuilt = _merge_saved_slots(tournament_id, rebuild, replace=True, conn=conn)
    if rebuilt.get("error"):
        return attach_knockout_stale(rebuilt, stale)

    inserted = int(merged.get("inserted") or 0) + int(rebuilt.get("inserted") or 0)
    updated = int(merged.get("updated") or 0) + int(rebuilt.get("updated") or 0)
    if not inserted and not updated:
        if pending_units and not stale:
            return {
                "status": "pending",
                "reason": "group_stage_incomplete",
                "pending_units": pending_units,
            }
        reason = "knockout_started" if stale else "knockout_already_configured"
        return attach_knockout_stale({"status": "skipped", "reason": reason}, stale)
    return attach_knockout_stale(
        {
            "status": "ok",
            "inserted": inserted,
            "updated": updated,
            "knockout": [*(merged.get("knockout") or []), *(rebuilt.get("knockout") or [])],
        },
        stale,
    )


def _merge_saved_slots(
    tournament_id: int,
    slots: list[dict[str, Any]],
    *,
    replace: bool,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Write generated slots. ``replace`` reseats players on slots that have no result yet."""
    if not slots:
        return {"status": "ok", "inserted": 0, "updated": 0, "knockout": []}
    return _merge_bracket_knockout_slots(
        tournament_id,
        slots,
        replace_unfinished_players=replace,
        conn=conn,
    )

def _finished_match_row(cursor: sqlite3.Cursor, match_id: int) -> sqlite3.Row | None:
    """The finished match a knockout slot is about, read on the same connection the
    writes below use. Reading it through the ORM session instead would be the one
    place in this package where two connections look at the same rows, and the
    session can hold a version the raw connection has already changed."""
    cursor.execute(
        """
        SELECT id, status, phase, player1_name, player2_name, winner_name,
               player1_sets, player2_sets, sets_history, result_note, finish_reason,
               entrant1_id, entrant2_id, winner_entrant_id
        FROM matches WHERE id = ?
        """,
        (int(match_id),),
    )
    row = cursor.fetchone()
    return row if row and row["status"] == "finished" else None


def advance_knockout(
    match_id: int,
    tournament_id: int,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """After a knockout match finishes, find the matching slot, persist the result,
    and auto-advance winners to the next round (SF→Final/3rd place)."""
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            match = _finished_match_row(cursor, match_id)
            if not match:
                return False

            p1 = match["player1_name"]
            p2 = match["player2_name"]
            winner = match["winner_name"] or winner_by_sets(p1, p2, match["player1_sets"], match["player2_sets"])
            if not winner:
                logger.warning("knockout_match_without_winner", match_id=match_id, tournament_id=tournament_id)
                return False

            sets_history = json.loads(match["sets_history"]) if match["sets_history"] else []
            score_parts = []
            for s in sets_history:
                g1, g2 = s.get("player1_games", 0), s.get("player2_games", 0)
                if g1 == 0 and g2 == 0 and s.get("tiebreak_loser_points") is None:
                    continue
                score_parts.append(f"{g1}:{g2}")
            score_summary = " ".join(score_parts)
            slot = knockout_slot_for(cursor, tournament_id, match)
            if not slot:
                if is_knockout_stage_phase(match["phase"]):
                    # a knockout result with no slot to carry it: the bracket will not move
                    logger.warning(
                        "knockout_slot_not_found",
                        match_id=match_id, tournament_id=tournament_id, phase=match["phase"],
                    )
                return False

            # From here on the bracket's own spelling of each side is used, so the next
            # round shows the pair exactly as the draw has it ("Nowak / Kowal", whichever
            # order the tablet sent).
            side = winning_side(slot, match, winner)
            if not side:
                logger.warning("knockout_winner_not_in_slot", match_id=match_id, slot_id=slot["id"])
                return False
            p1, p2 = slot["player1_name"], slot["player2_name"]
            winner = p1 if side == 1 else p2

            # Update the slot with winner and score
            cursor.execute("""
                UPDATE bracket_knockout
                SET winner_name = ?, score_summary = ?, finish_reason = ?, result_note = ?
                WHERE id = ?
            """, (winner, score_summary, match["finish_reason"] or 'normal', match["result_note"], slot["id"]))

            loser = p2 if winner == p1 else p1
            source = _coded_knockout_slot(cursor, tournament_id, int(slot["id"]))
            kind = round_kind(source) if source is not None else None
            if slot["winner_to"] or slot["loser_to"]:
                _advance_by_feeds(cursor, tournament_id, slot["winner_to"], winner)
                _advance_by_feeds(cursor, tournament_id, slot["loser_to"], loser)
            elif kind == "semifinal" and source is not None:
                _advance_to_next_round(cursor, tournament_id, source, slot["position"], winner, loser)
            elif kind == "quarterfinal" and source is not None:
                _advance_quarterfinal(cursor, tournament_id, source, slot["position"], winner)

            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, conn=shared)
        logger.info("knockout_advanced", match_id=match_id, winner=winner, phase=slot["phase"])
        return True

    except Exception as e:
        if not owns:
            raise
        logger.error("advance_knockout_error", error=str(e), match_id=match_id)
        return False

def _advance_by_feeds(cursor, tournament_id: int, feed: str | None, player_name: str) -> None:
    """Write a player into the slot side named by a winner_to / loser_to feed."""
    target = _decode_feed(feed)
    if not target or not player_name:
        return
    phase, position, side = target
    cursor.execute(
        "SELECT id, player1_name, player2_name FROM bracket_knockout WHERE tournament_id = ? AND phase = ? AND position = ?",
        (tournament_id, phase, position),
    )
    row = cursor.fetchone()
    if row:
        _assign_knockout_slot_player(cursor, row, side, player_name)


def _coded_knockout_slot(cursor, tournament_id: int, slot_id: int):
    """One knockout slot after its phase columns have been brought in line with the label."""
    refresh_phase_codes(cursor, ("bracket_knockout",))
    cursor.execute(
        """
        SELECT id, tournament_id, phase, position, player1_name, player2_name, winner_name,
               stage, draw, round, category_id
        FROM bracket_knockout WHERE tournament_id = ? AND id = ?
        """,
        (tournament_id, slot_id),
    )
    return cursor.fetchone()


def _knockout_rows(cursor, tournament_id: int):
    """Every knockout slot, with phase columns current, for finding the next round."""
    refresh_phase_codes(cursor, ("bracket_knockout",))
    cursor.execute(
        """
        SELECT id, phase, position, player1_name, player2_name, winner_name,
               stage, draw, round, category_id
        FROM bracket_knockout WHERE tournament_id = ?
        """,
        (tournament_id,),
    )
    return cursor.fetchall()


def _advance_to_next_round(cursor, tournament_id: int, source, sf_position: int, winner: str, loser: str) -> None:
    """Fill the final and the match for 3rd in this slot's category and draw."""
    rows = _knockout_rows(cursor, tournament_id)
    category_id, draw, partition = source["category_id"], source["draw"], label_partition(source)
    final_slot = next((slot for slot in rows if row_is_round(slot, "final", category_id, draw, partition)), None)
    third_slot = next((slot for slot in rows if row_is_round(slot, "third_place", category_id, draw, partition)), None)
    target_side = 1 if int(sf_position) == 1 else 2
    if final_slot:
        _assign_knockout_slot_player(cursor, final_slot, target_side, winner)
    if third_slot:
        _assign_knockout_slot_player(cursor, third_slot, target_side, loser)


def _advance_quarterfinal(cursor, tournament_id: int, source, qf_position: int, winner: str) -> None:
    """Feed a quarterfinal winner into the matching semifinal of the same category and draw."""
    rows = _knockout_rows(cursor, tournament_id)
    semis = [
        slot for slot in rows
        if row_is_round(slot, "semifinal", source["category_id"], source["draw"], label_partition(source))
    ]
    semis.sort(key=lambda slot: int(slot["position"] or 0))
    if not semis:
        return
    position = int(qf_position or 1)
    sf_index = 0 if position <= 2 else 1
    side = 1 if position % 2 == 1 else 2
    if sf_index >= len(semis):
        return
    _assign_knockout_slot_player(cursor, semis[sf_index], side, winner)

def _knockout_slot_targets(cursor, tournament_id: int, slot) -> list[tuple]:
    """Where a slot's winner and loser go: ``[(target_row, side, "winner"|"loser")]``."""
    rows = _knockout_rows(cursor, tournament_id)
    targets: list[tuple] = []
    if slot["winner_to"] or slot["loser_to"]:
        for feed, role in ((slot["winner_to"], "winner"), (slot["loser_to"], "loser")):
            target = _decode_feed(feed)
            if not target:
                continue
            phase, position, side = target
            row = next((item for item in rows if item["phase"] == phase and int(item["position"] or 0) == position), None)
            if row:
                targets.append((row, side, role))
        return targets
    source = next((row for row in rows if row["id"] == slot["id"]), None)
    if source is None:
        return targets
    kind = round_kind(source)
    category_id, draw, partition = source["category_id"], source["draw"], label_partition(source)
    if kind == "semifinal":
        side = 1 if int(slot["position"] or 1) == 1 else 2
        final = next((row for row in rows if row_is_round(row, "final", category_id, draw, partition)), None)
        third = next((row for row in rows if row_is_round(row, "third_place", category_id, draw, partition)), None)
        if final:
            targets.append((final, side, "winner"))
        if third:
            targets.append((third, side, "loser"))
    elif kind == "quarterfinal":
        semis = sorted(
            (row for row in rows if row_is_round(row, "semifinal", category_id, draw, partition)),
            key=lambda row: int(row["position"] or 0),
        )
        position = int(slot["position"] or 1)
        index = 0 if position <= 2 else 1
        if index < len(semis):
            targets.append((semis[index], 1 if position % 2 == 1 else 2, "winner"))
    return targets


def knockout_correction_blocker(
    tournament_id: int,
    player1: str,
    player2: str,
    phase: str | None,
    new_winner: str,
    match_id: int | None = None,
) -> str | None:
    """Phase of an already played later match that a changed winner would invalidate, if any."""
    with db_conn() as conn:
        cursor = conn.cursor()
        match = match_sides(cursor, match_id, player1, player2)
        slot = decided_knockout_slot(cursor, tournament_id, match, phase)
        if not slot or not slot["winner_name"]:
            return None
        old_side = slot_side(slot, slot["winner_name"])
        new_side = slot_side(slot, new_winner, match)
        if slot["winner_name"] == new_winner or (new_side is not None and new_side == old_side):
            return None
        # in the bracket's own spelling: that is what the later slots hold
        old_winner = slot["winner_name"]
        old_loser = slot["player2_name"] if old_side == 1 else slot["player1_name"]
        for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
            seated = row["player1_name"] if side == 1 else row["player2_name"]
            moved = old_winner if role == "winner" else old_loser
            if seated == moved and row["winner_name"]:
                return str(row["phase"])
        return None


def correct_knockout_result(
    match_id: int,
    tournament_id: int,
    previous_winner: str | None,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """Apply a corrected knockout result: update the slot and, when the winner changed,
    swap the players already moved on (the later matches must not be played yet)."""
    shared = conn
    owns = shared is None
    try:
        with join_conn(shared) as conn:
            cursor = conn.cursor()
            match = _finished_match_row(cursor, match_id)
            if not match:
                return False
            p1, p2 = match["player1_name"], match["player2_name"]
            winner = match["winner_name"] or winner_by_sets(p1, p2, match["player1_sets"], match["player2_sets"])
            if not winner:
                logger.warning("knockout_match_without_winner", match_id=match_id, tournament_id=tournament_id)
                return False
            sets_history = json.loads(match["sets_history"]) if match["sets_history"] else []
            score_summary = " ".join(
                f"{s.get('player1_games', 0)}:{s.get('player2_games', 0)}"
                for s in sets_history
                if s.get("player1_games", 0) or s.get("player2_games", 0) or s.get("tiebreak_loser_points") is not None
            )
            slot = decided_knockout_slot(cursor, tournament_id, match, match["phase"])
            if not slot:
                return False
            won = winning_side(slot, match, winner)
            if not won:
                logger.warning("knockout_winner_not_in_slot", match_id=match_id, slot_id=slot["id"])
                return False
            # from here on the bracket's own spelling, as advance_knockout wrote it into later slots
            p1, p2 = slot["player1_name"], slot["player2_name"]
            winner, loser = (p1, p2) if won == 1 else (p2, p1)
            old_winner = slot["winner_name"] or previous_winner
            old_side = slot_side(slot, old_winner, match)
            if old_side:
                old_winner = p1 if old_side == 1 else p2
            cursor.execute(
                "UPDATE bracket_knockout SET winner_name = ?, score_summary = ?, finish_reason = ?, result_note = ? WHERE id = ?",
                (winner, score_summary, match["finish_reason"] or "normal", match["result_note"], slot["id"]),
            )
            if old_winner and old_winner != winner and old_winner in (p1, p2):
                old_loser = p2 if old_winner == p1 else p1
                for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
                    column = "player1_name" if side == 1 else "player2_name"
                    seated = row[column]
                    moved, replacement = (old_winner, winner) if role == "winner" else (old_loser, loser)
                    if row["winner_name"]:
                        continue
                    if seated == moved or _is_knockout_placeholder_name(seated):
                        cursor.execute(f"UPDATE bracket_knockout SET {column} = ? WHERE id = ?", (replacement, row["id"]))
            elif not old_winner:
                for row, side, role in _knockout_slot_targets(cursor, tournament_id, slot):
                    _assign_knockout_slot_player(cursor, row, side, winner if role == "winner" else loser)
            if owns:
                conn.commit()
        ensure_knockout_schedule_entries(tournament_id, conn=shared)
        logger.info("knockout_result_corrected", match_id=match_id, winner=winner, previous=old_winner)
        return True
    except Exception as e:
        if not owns:
            raise
        logger.error("correct_knockout_result_error", error=str(e), match_id=match_id)
        return False


def swap_knockout_players(
    tournament_id: int,
    first: dict[str, Any],
    second: dict[str, Any],
) -> str | None:
    """Swap two players between knockout slots of one category before either has played.

    ``first`` / ``second`` are ``{"slot_id": int, "side": 1|2}``. Returns an error code or None.
    """
    with db_conn() as conn:
        cursor = conn.cursor()
        refresh_phase_codes(cursor, ("bracket_knockout",))
        rows = []
        for ref in (first, second):
            cursor.execute(
                """
                SELECT id, phase, player1_name, player2_name, winner_name, category_id,
                       entrant1_id, entrant2_id
                FROM bracket_knockout WHERE tournament_id = ? AND id = ?
                """,
                (tournament_id, int(ref.get("slot_id") or 0)),
            )
            row = cursor.fetchone()
            side = int(ref.get("side") or 0)
            if not row or side not in (1, 2):
                return "slot_not_found"
            rows.append((row, side))
        (row_a, side_a), (row_b, side_b) = rows
        if row_a["id"] == row_b["id"] and side_a == side_b:
            return "same_place"
        same_category = row_a["category_id"] is not None and row_a["category_id"] == row_b["category_id"]
        if not same_category:
            # No category on either row: the columns cannot decide, so the label prefix still does.
            leftover = row_a["category_id"] is None and row_b["category_id"] is None
            same_prefix = row_a["phase"].split(" — ")[0] == row_b["phase"].split(" — ")[0]
            if not (leftover and same_prefix):
                return "different_category"
        name_a = row_a["player1_name" if side_a == 1 else "player2_name"]
        name_b = row_b["player1_name" if side_b == 1 else "player2_name"]
        id_a = row_a["entrant1_id" if side_a == 1 else "entrant2_id"]
        id_b = row_b["entrant1_id" if side_b == 1 else "entrant2_id"]
        if _is_knockout_placeholder_name(name_a) or _is_knockout_placeholder_name(name_b):
            return "player_not_known"
        if row_a["winner_name"] or row_b["winner_name"]:
            return "already_played"
        # A namesake who already played is not these entrants. Only a decided slot that
        # holds one of these ids blocks the swap. A slot with no ids is not a guess.
        moving = [value for value in (id_a, id_b) if value]
        if not moving:
            missing_ids("knockout_played", tournament_id=tournament_id)
        else:
            marks = ",".join("?" * len(moving))
            cursor.execute(
                f"""
                SELECT id FROM bracket_knockout
                WHERE tournament_id = ? AND winner_name IS NOT NULL
                  AND id NOT IN (?, ?)
                  AND (entrant1_id IN ({marks}) OR entrant2_id IN ({marks}))
                LIMIT 1
                """,
                (tournament_id, row_a["id"], row_b["id"], *moving, *moving),
            )
            if cursor.fetchone():
                return "already_played"
        cursor.execute(
            """
            SELECT COUNT(*) AS started FROM tournament_schedule
            WHERE tournament_id = ? AND source_type = 'knockout' AND source_ref_id IN (?, ?)
              AND (match_id IS NOT NULL OR status IN ('in_progress', 'live', 'completed'))
            """,
            (tournament_id, row_a["id"], row_b["id"]),
        )
        if int(cursor.fetchone()["started"] or 0):
            return "already_played"
        column_a = "player1_name" if side_a == 1 else "player2_name"
        column_b = "player1_name" if side_b == 1 else "player2_name"
        id_column_a = "entrant1_id" if side_a == 1 else "entrant2_id"
        id_column_b = "entrant1_id" if side_b == 1 else "entrant2_id"
        # The id moves with the player. Setting it in the same UPDATE keeps the trigger from
        # clearing it when two entrants share the display name.
        if id_b:
            cursor.execute(
                f"UPDATE bracket_knockout SET {column_a} = ?, {id_column_a} = ? WHERE id = ?",
                (name_b, id_b, row_a["id"]),
            )
        else:
            cursor.execute(f"UPDATE bracket_knockout SET {column_a} = ? WHERE id = ?", (name_b, row_a["id"]))
        if id_a:
            cursor.execute(
                f"UPDATE bracket_knockout SET {column_b} = ?, {id_column_b} = ? WHERE id = ?",
                (name_a, id_a, row_b["id"]),
            )
        else:
            cursor.execute(f"UPDATE bracket_knockout SET {column_b} = ? WHERE id = ?", (name_a, row_b["id"]))
        conn.commit()
    ensure_knockout_schedule_entries(tournament_id)
    logger.info("knockout_players_swapped", tournament_id=tournament_id, first=name_a, second=name_b)
    return None


def _iter_group_competitors(group: dict) -> list[dict[str, int | None]]:
    """Normalize group payload into person vs team competitor rows."""
    entries: list[dict[str, int | None]] = []
    seen: set[tuple] = set()

    def _add(player_id: int | None, team_id: int | None) -> None:
        key = (player_id, team_id)
        if key in seen:
            return
        seen.add(key)
        entries.append({"player_id": player_id, "team_id": team_id})

    for item in group.get("players") or []:
        if isinstance(item, dict):
            raw_team = item.get("team_id")
            raw_player = item.get("player_id") if item.get("player_id") is not None else item.get("id")
            if raw_team:
                _add(None, int(raw_team))
            elif raw_player:
                _add(int(raw_player), None)
            continue
        if item:
            _add(int(item), None)
    for item in group.get("teams") or []:
        if isinstance(item, dict):
            raw_team = item.get("team_id") if item.get("team_id") is not None else item.get("id")
            if raw_team:
                _add(None, int(raw_team))
            continue
        if item:
            _add(None, int(item))
    return entries


def save_bracket_groups(tournament_id: int, groups: list[dict]) -> bool:
    """Replace all bracket groups for a tournament.
    groups: [{"name": "A", "players": [player_id, ...], "teams": [team_id, ...]}, ...]
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            # A group keeps its id when its name stays, so planned slots and played matches
            # stay linked; only groups that are gone are deleted.
            cursor.execute("SELECT id, name FROM bracket_groups WHERE tournament_id = ?", (tournament_id,))
            existing_ids = {str(row["name"]): int(row["id"]) for row in cursor.fetchall()}
            cursor.execute(
                "DELETE FROM bracket_group_players WHERE group_id IN "
                "(SELECT id FROM bracket_groups WHERE tournament_id = ?)",
                (tournament_id,)
            )
            wanted_names = {str(g.get("name") or "") for g in groups}
            for name, group_id in existing_ids.items():
                if name not in wanted_names:
                    cursor.execute("DELETE FROM bracket_groups WHERE id = ?", (group_id,))

            # Build player_id -> full name lookup
            cursor.execute(
                "SELECT id, last_name, name FROM players WHERE tournament_id = ?",
                (tournament_id,)
            )
            name_map = {}
            for row in cursor.fetchall():
                full = (row["name"] or "").strip()
                name_map[row["id"]] = full if full else (row["last_name"] or "").strip()

            cursor.execute(
                "SELECT id, display_name FROM tournament_teams WHERE tournament_id = ?",
                (tournament_id,),
            )
            team_map = {int(row["id"]): str(row["display_name"] or "") for row in cursor.fetchall()}

            members_by_group: dict[int, set] = {}
            for idx, g in enumerate(groups):
                category_id = g.get("tournament_category_id")
                play_format = normalize_play_format(g.get("play_format"))
                gid = existing_ids.get(str(g["name"]))
                if gid:
                    cursor.execute(
                        "UPDATE bracket_groups SET order_num = ?, tournament_category_id = ?, play_format = ? WHERE id = ?",
                        (idx, category_id, play_format, gid),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO bracket_groups (
                            tournament_id, name, order_num, tournament_category_id, play_format
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (tournament_id, g["name"], idx, category_id, play_format),
                    )
                    gid = cursor.lastrowid or 0
                members = members_by_group.setdefault(int(gid), set())
                for competitor in _iter_group_competitors(g):
                    team_id = competitor.get("team_id")
                    player_id = competitor.get("player_id")
                    if team_id:
                        pname = team_map.get(int(team_id), "")
                        if not pname:
                            continue
                        cursor.execute(
                            """
                            INSERT INTO bracket_group_players (group_id, player_id, player_name, team_id)
                            VALUES (?, NULL, ?, ?)
                            """,
                            (gid, pname, int(team_id)),
                        )
                        members.add(pname)
                        continue
                    if not player_id:
                        continue
                    pname = name_map.get(player_id, "")
                    if pname:
                        cursor.execute(
                            """
                            INSERT INTO bracket_group_players (group_id, player_id, player_name, team_id)
                            VALUES (?, ?, ?, NULL)
                            """,
                            (gid, player_id, pname),
                        )
                        members.add(pname)

            # Unplayed slots whose pair is no longer in that group go; everything else stays.
            cursor.execute(
                """
                SELECT id, bracket_group_id, player1_name, player2_name, match_id, status
                FROM tournament_schedule
                WHERE tournament_id = ? AND source_type IN ('group', 'group_rematch')
                """,
                (tournament_id,),
            )
            for row in cursor.fetchall():
                group_members = members_by_group.get(int(row["bracket_group_id"] or 0))
                pair_still_there = bool(
                    group_members
                    and row["player1_name"] in group_members
                    and row["player2_name"] in group_members
                )
                played = bool(row["match_id"]) or str(row["status"] or "") in {"completed", "in_progress", "live"}
                if not pair_still_there and not played:
                    cursor.execute("DELETE FROM tournament_schedule WHERE id = ?", (row["id"],))
            conn.commit()
            logger.info("bracket_groups_saved", tournament_id=tournament_id, count=len(groups))
        # A new draw means new fixtures: forget matches deleted from the previous one.
        clear_removed_fixtures(tournament_id)
        migrate_tournament_categories_from_legacy(tournament_id)
        ensure_group_schedule_entries(tournament_id)
        maybe_generate_knockout_from_completed_groups(tournament_id)
        return True
    except Exception as e:
        logger.error("save_bracket_groups_error", error=str(e))
        return False

def fetch_bracket_groups(tournament_id: int) -> list[dict]:
    """Get all bracket groups with players for a tournament."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, order_num, tournament_category_id, play_format
                FROM bracket_groups
                WHERE tournament_id = ?
                ORDER BY order_num
                """,
                (tournament_id,),
            )
            groups = []
            for g in cursor.fetchall():
                cursor.execute(
                    "SELECT player_id, player_name, team_id, entrant_id FROM bracket_group_players WHERE group_id = ?",
                    (g["id"],),
                )
                players = [
                    {
                        "player_id": r["player_id"],
                        "name": r["player_name"],
                        "team_id": r["team_id"],
                        "entrant_id": r["entrant_id"],
                    }
                    for r in cursor.fetchall()
                ]
                play_format = g["play_format"] if "play_format" in g.keys() else DEFAULT_PLAY_FORMAT
                groups.append({
                    "id": g["id"],
                    "name": g["name"],
                    "tournament_category_id": g["tournament_category_id"],
                    "play_format": normalize_play_format(play_format),
                    "players": players,
                })
            return groups
    except Exception as e:
        logger.error("fetch_bracket_groups_error", error=str(e))
        return []

def save_bracket_knockout(tournament_id: int, slots: list[dict]) -> bool:
    """Save knockout bracket slots."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM bracket_knockout WHERE tournament_id = ?", (tournament_id,))
            for slot in slots:
                cursor.execute(
                    "INSERT INTO bracket_knockout (tournament_id, phase, position, "
                    "player1_name, player2_name, winner_name, score_summary, finish_reason, result_note, winner_to, loser_to) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (tournament_id, slot["phase"], slot.get("position", 1),
                     slot.get("player1_name"), slot.get("player2_name"),
                     slot.get("winner_name"), slot.get("score_summary"),
                     slot.get("finish_reason", "normal"), slot.get("result_note"),
                     slot.get("winner_to"), slot.get("loser_to"))
                )
            conn.commit()
            logger.info("bracket_knockout_saved", tournament_id=tournament_id, count=len(slots))
        ensure_knockout_schedule_entries(tournament_id)
        return True
    except Exception as e:
        logger.error("save_bracket_knockout_error", error=str(e))
        return False

def fetch_bracket_knockout(tournament_id: int) -> list[dict]:
    """Get knockout bracket slots."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, phase, position, player1_name, player2_name, winner_name, score_summary, finish_reason, result_note, "
                "winner_to, loser_to, entrant1_id, entrant2_id "
                "FROM bracket_knockout WHERE tournament_id = ? ORDER BY phase, position",
                (tournament_id,)
            )
            return [dict(r) for r in cursor.fetchall()]
    except Exception as e:
        logger.error("fetch_bracket_knockout_error", error=str(e))
        return []

def _detect_knockout_result(
    cursor,
    p1: str,
    p2: str,
    start_date: str,
    end_date: str,
    tournament_id: int | None = None,
    phase: str | None = None,
    entrant1_id: int | None = None,
    entrant2_id: int | None = None,
) -> dict | None:
    """The finished match of this knockout slot, by its entrant ids.

    A slot with no ids has no result. A later match of two namesakes is not this slot.
    """
    if not p1 or not p2:
        return None
    side1, side2 = _as_id(entrant1_id), _as_id(entrant2_id)
    if not side1 or not side2 or side1 == side2:
        missing_ids("knockout_result", phase=phase or "")
        return None

    end_ts = end_date + "T23:59:59"
    tournament_clause = "AND tournament_id = ?" if tournament_id is not None else ""
    tournament_params = [tournament_id] if tournament_id is not None else []
    picked = (
        "id, entrant1_id, entrant2_id, winner_entrant_id, player1_name, player2_name, "
        "player1_sets, player2_sets, sets_history, winner_name, finish_reason, result_note"
    )

    def _fetch_finished_match(match_phase: str | None) -> sqlite3.Row | None:
        phase_clause = "AND phase = ?" if match_phase else ""
        phase_params = [match_phase] if match_phase else []
        cursor.execute(
            f"""
            SELECT {picked}
            FROM matches
            WHERE status = 'finished'
              AND COALESCE(finish_reason, 'normal') != 'test'
              {tournament_clause}
              {phase_clause}
              AND ((entrant1_id = ? AND entrant2_id = ?) OR (entrant1_id = ? AND entrant2_id = ?))
              AND created_at >= ? AND created_at <= ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (*tournament_params, *phase_params, side1, side2, side2, side1, start_date, end_ts),
        )
        return cursor.fetchone()

    row = _fetch_finished_match(phase)
    if not row and phase and phase != "Pucharowa":
        row = _fetch_finished_match("Pucharowa")
    if not row and not phase:
        row = _fetch_finished_match(None)
    if not row:
        return None

    flipped = row["entrant1_id"] == side2
    sh = json.loads(row["sets_history"]) if row["sets_history"] else []
    sh = [s for s in sh if not _is_empty_set(s)]
    score_parts = [_format_set_score(s, flipped) for s in sh]
    sets_detail = [_build_set_detail(s, flipped) for s in sh]

    winner_id = _as_id(row["winner_entrant_id"])
    if not winner_id:
        if row["winner_name"] == row["player1_name"]:
            winner_id = _as_id(row["entrant1_id"])
        elif row["winner_name"] == row["player2_name"]:
            winner_id = _as_id(row["entrant2_id"])
    if winner_id == side1:
        mapped_winner = p1
    elif winner_id == side2:
        mapped_winner = p2
    else:
        mapped_winner = ""
    if mapped_winner in (p1, p2):
        winner = mapped_winner
    else:
        winner = _winner_from_set_details(sets_detail, p1, p2, mapped_winner)
        winner_id = side1 if winner == p1 else side2 if winner == p2 else winner_id
    return {
        "winner": winner,
        "winner_entrant_id": winner_id,
        "score": "  ".join(score_parts),
        "sets": sets_detail,
        "finish_reason": row["finish_reason"],
        "result_note": row["result_note"],
    }

def get_full_bracket(tournament_id: int, conn: sqlite3.Connection | None = None) -> dict:
    """Get complete bracket data for a tournament."""
    owns = conn is None
    try:
        with join_conn(conn) as held:
            cursor = held.cursor()

            # Tournament info
            cursor.execute("SELECT name, start_date, end_date, country, table_order FROM tournaments WHERE id = ?", (tournament_id,))
            t = cursor.fetchone()
            if not t:
                return {"error": "Tournament not found"}

            start_date = t["start_date"]
            end_date = t["end_date"]

            # Groups + standings
            cursor.execute(
                "SELECT id, name, play_format FROM bracket_groups WHERE tournament_id = ? ORDER BY order_num",
                (tournament_id,)
            )
            group_rows = cursor.fetchall()

            groups_data = []
            for g in group_rows:
                members = group_members(cursor, g["id"])
                player_names = [name for name, _ in members]
                matches = group_matches(cursor, tournament_id, g["id"], members)
                standings, match_results = _compute_standings(player_names, matches, t["table_order"])
                entrant_of = {name: entrant for name, entrant in members}
                for row in standings:
                    row["entrant_id"] = entrant_of.get(row["name"])
                play_format = g["play_format"] if "play_format" in g.keys() else DEFAULT_PLAY_FORMAT
                groups_data.append({
                    "id": g["id"],
                    "name": g["name"],
                    "play_format": normalize_play_format(play_format),
                    "players": [{"name": name, "entrant_id": entrant} for name, entrant in members],
                    "standings": standings,
                    "matches": match_results,
                })

            # Knockout
            cursor.execute(
                "SELECT phase, stage, draw, round, category_id, position, player1_name, player2_name, "
                "entrant1_id, entrant2_id, winner_name, winner_entrant_id, score_summary, finish_reason, result_note "
                "FROM bracket_knockout WHERE tournament_id = ? ORDER BY phase, position",
                (tournament_id,)
            )
            knockout_rows = cursor.fetchall()

            knockout: dict[str, list[dict[str, Any]]] = {}
            for r in knockout_rows:
                phase = r["phase"]
                slot = {
                    "position": r["position"],
                    "stage": r["stage"],
                    "draw": r["draw"],
                    "round": r["round"],
                    "category_id": r["category_id"],
                    "player1": r["player1_name"],
                    "player2": r["player2_name"],
                    "entrant1_id": r["entrant1_id"],
                    "entrant2_id": r["entrant2_id"],
                    "winner": r["winner_name"],
                    "winner_entrant_id": r["winner_entrant_id"],
                    "score": r["score_summary"],
                    "finish_reason": r["finish_reason"],
                    "result_note": r["result_note"],
                    "sets": None,
                }
                # Auto-detect result from match data (always, to populate sets)
                if slot["player1"] and slot["player2"]:
                    result = _detect_knockout_result(
                        cursor, slot["player1"], slot["player2"], start_date, end_date, tournament_id, phase,
                        entrant1_id=r["entrant1_id"], entrant2_id=r["entrant2_id"],
                    )
                    if result:
                        slot["winner"] = result["winner"]
                        slot["winner_entrant_id"] = result.get("winner_entrant_id") or slot["winner_entrant_id"]
                        slot["score"] = result["score"]
                        slot["finish_reason"] = result.get("finish_reason")
                        slot["result_note"] = result.get("result_note")
                        slot["sets"] = result.get("sets")

                knockout.setdefault(phase, []).append(slot)

            return {
                "tournament": {
                    "id": tournament_id,
                    "name": t["name"],
                    "country": (t["country"] or "").strip().upper(),
                    "table_order": t["table_order"],
                    **title_fields_with(cursor, tournament_id, t["name"]),
                },
                "groups": groups_data,
                "knockout": knockout,
                "players": bracket_player_directory(cursor, tournament_id),
                "awaiting_draw": categories_awaiting_draw(cursor, tournament_id),
            }
    except Exception as e:
        if not owns:
            raise
        logger.error("get_full_bracket_error", error=str(e))
        return {"error": str(e)}

def generate_knockout_from_standings(tournament_id: int) -> dict:
    """Auto-generate knockout bracket from completed group standings."""
    try:
        bracket = get_full_bracket(tournament_id)
        generated = _compute_knockout_slots_from_bracket(bracket.get("groups", []))
        if generated.get("error"):
            return generated
        slots = generated.get("knockout", [])

        save_bracket_knockout(tournament_id, slots)
        ensure_knockout_schedule_entries(tournament_id)
        return {"status": "ok", "knockout": slots}
    except Exception as e:
        logger.error("generate_knockout_error", error=str(e))
        return {"error": str(e)}


# Imported last: categories and schedule import this module too.
from .categories import migrate_tournament_categories_from_legacy  # noqa: E402
from .schedule import (  # noqa: E402
    clear_removed_fixtures,
    ensure_group_rematch_schedule_entries,
    ensure_group_schedule_entries,
    ensure_knockout_schedule_entries,
)
