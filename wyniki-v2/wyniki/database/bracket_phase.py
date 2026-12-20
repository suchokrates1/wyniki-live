"""Match context and group/knockout phase names."""
from typing import Any

from ..config import logger
from ..services.phase_codes import GROUP_PHASE, GROUP_REMATCH_PHASE, is_group_play
from .connection import db_conn
from .entrant_reads import _as_id, missing_ids
from .phase_columns import refresh_phase_codes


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
