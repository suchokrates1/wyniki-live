"""Drop an unassigned plan row that repeats a fixture already on the plan."""
import sqlite3
from typing import Any

from ..services.teams import competitor_identity_key
from .phase_columns import label_partition, refresh_phase_codes


def _schedule_entry_is_assigned(court_id: Any, scheduled_time: Any) -> bool:
    return bool(str(court_id or "").strip() and str(scheduled_time or "").strip())

def _schedule_entry_is_unplaced(
    *,
    court_id: Any,
    scheduled_time: Any,
    match_id: Any = None,
    status: Any = None,
) -> bool:
    """True when a schedule row still belongs in the unassigned pool."""
    if match_id not in (None, "", 0):
        return False
    if str(status or "").strip().lower() == "completed":
        return False
    return not _schedule_entry_is_assigned(court_id, scheduled_time)

def _schedule_entry_priority(row: sqlite3.Row | dict[str, Any]) -> tuple[int, int, int, int]:
    """Higher tuple values mean the row should be kept over duplicates."""
    has_match = row["match_id"] not in (None, "", 0) if isinstance(row, dict) else row["match_id"] is not None
    assigned = _schedule_entry_is_assigned(row["court_id"], row["scheduled_time"])
    has_group = row["bracket_group_id"] not in (None, "", 0) if isinstance(row, dict) else row["bracket_group_id"] is not None
    row_id = int(row["id"] or 0)
    return (
        1 if has_match else 0,
        1 if assigned else 0,
        1 if has_group else 0,
        -row_id,
    )

def _entrant_pair(row: dict[str, Any]) -> frozenset[int] | None:
    first, second = row.get("entrant1_id"), row.get("entrant2_id")
    if not first or not second or int(first) == int(second):
        return None
    return frozenset((int(first), int(second)))


def _rows_are_one_fixture(left: dict[str, Any], right: dict[str, Any]) -> bool:
    """The same pair's two rows are one fixture.

    Same category, draw, round and group ("Finał" and "Final" of Grupa A). Or the same
    label when one of them has no category yet, so a coded draft does not sit beside the
    completed row it repeats. Grupa A and Grupa B stay apart, and so do two categories
    and a main final beside a consolation final.
    """
    same_round = (
        left["category_id"] is not None
        and left["category_id"] == right["category_id"]
        and left["stage"] == right["stage"]
        and left["draw"] == right["draw"]
        and left["round"] == right["round"]
        and label_partition(left).casefold() == label_partition(right).casefold()
    )
    same_label = str(left["phase"] or "").strip().casefold() == str(right["phase"] or "").strip().casefold()
    if not same_label:
        same = False
    else:
        same = left["category_id"] is None or right["category_id"] is None or left["category_id"] == right["category_id"]
    # Two namesakes are two fixtures even when the label says they are one.
    return _one_fixture(left, right, same_round or same)


def _one_fixture(left: dict[str, Any], right: dict[str, Any], by_label: bool) -> bool:
    """The same fixture only when the entrant ids agree.

    A row with no ids is not folded into a row that has them: the shared display
    name is not enough. Two rows that both lack ids still share a label.
    """
    left_ids, right_ids = _entrant_pair(left), _entrant_pair(right)
    if left_ids and right_ids:
        return left_ids == right_ids and by_label
    if left_ids or right_ids:
        return False
    return by_label


def _prune_duplicate_schedule_entries(cursor: sqlite3.Cursor, tournament_id: int) -> int:
    """Drop an unassigned row that repeats a fixture already on the plan."""
    refresh_phase_codes(cursor, ("tournament_schedule",))
    cursor.execute(
        """
        SELECT id, phase, stage, draw, round, category_id, player1_name, player2_name,
               entrant1_id, entrant2_id, court_id, scheduled_time, match_id, bracket_group_id, status
        FROM tournament_schedule
        WHERE tournament_id = ?
        ORDER BY id
        """,
        (tournament_id,),
    )
    by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in (dict(item) for item in cursor.fetchall()):
        players = sorted(
            [
                competitor_identity_key(row["player1_name"]),
                competitor_identity_key(row["player2_name"]),
            ]
        )
        if not players[0] or not players[1]:
            continue
        by_pair.setdefault((players[0], players[1]), []).append(row)

    deleted = 0
    for entries in by_pair.values():
        parent = list(range(len(entries)))

        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        for index, entry in enumerate(entries):
            for earlier in range(index):
                if _rows_are_one_fixture(entry, entries[earlier]):
                    parent[find(index)] = find(earlier)
        clusters: dict[int, list[dict[str, Any]]] = {}
        for index, entry in enumerate(entries):
            clusters.setdefault(find(index), []).append(entry)
        for cluster in clusters.values():
            if len(cluster) <= 1:
                continue
            keeper = max(cluster, key=_schedule_entry_priority)
            for entry in cluster:
                if int(entry["id"]) == int(keeper["id"]):
                    continue
                if not _schedule_entry_is_unplaced(
                    court_id=entry["court_id"],
                    scheduled_time=entry["scheduled_time"],
                    match_id=entry["match_id"],
                    status=entry["status"],
                ):
                    continue
                cursor.execute(
                    "DELETE FROM tournament_schedule WHERE id = ? AND tournament_id = ?",
                    (entry["id"], tournament_id),
                )
                deleted += int(cursor.rowcount or 0)
    return deleted
