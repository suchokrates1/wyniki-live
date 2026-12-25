"""Assemble a series export from the batch read: allowed columns only."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..database.series_export import load_series_export
from .series_export_placings import placing_rows
from .series_export_score import (
    court_label,
    ended_word,
    match_category,
    match_group_name,
    match_round,
    set_details,
    sets_text,
    utc_stamp,
)

FORMAT_VERSION = 1


def _restricted_ids(loaded: dict[str, Any]) -> set[int]:
    return {int(row["global_player_id"]) for row in loaded["restrictions"]}


def _country(entry: dict[str, Any], restricted: set[int]) -> str:
    gid = entry.get("global_player_id")
    if gid and int(gid) in restricted:
        return ""
    return str(entry.get("country") or "")


def _by_tournament(rows: list[dict[str, Any]], tournament_id: int) -> list[dict[str, Any]]:
    return [row for row in rows if int(row["tournament_id"]) == tournament_id]


def _player_rows(tournament_id: int, loaded: dict[str, Any], restricted: set[int]) -> list[dict[str, Any]]:
    teams = _by_tournament(loaded["teams"], tournament_id)
    partner = {}
    team_of = {}
    for team in teams:
        a, b = int(team["player1_id"]), int(team["player2_id"])
        partner[a], partner[b] = b, a
        team_of[a] = team_of[b] = int(team["id"])
    rows = []
    for entry in _by_tournament(loaded["entries"], tournament_id):
        entry_id = int(entry["id"])
        rows.append({
            "tournament_id": tournament_id,
            "entry_id": entry_id,
            "global_player_id": entry.get("global_player_id") or "",
            "first_name": str(entry.get("first_name") or ""),
            "last_name": str(entry.get("last_name") or ""),
            "country": _country(entry, restricted),
            "gender": str(entry.get("gender") or ""),
            "category": str(entry.get("category") or ""),
            "team_id": team_of.get(entry_id, ""),
            "partner_entry_id": partner.get(entry_id, ""),
        })
    return rows


def _entrant_map(loaded: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {int(row["id"]): row for row in loaded.get("entrants") or []}


def _side_ids(entrant_id: Any, entrants: dict[int, dict[str, Any]]) -> tuple[Any, Any]:
    if not entrant_id:
        return "", ""
    row = entrants.get(int(entrant_id))
    if not row:
        return "", ""
    return (int(row["player_id"]) if row.get("player_id") else "", int(row["team_id"]) if row.get("team_id") else "")


def _winner_name(row: dict[str, Any]) -> str:
    """The winner exactly as that side is written: a pair's members may be stored in the other order."""
    side = {"a": "player1_name", "b": "player2_name"}.get(_winner_side(row), "winner_name")
    return str(row.get(side) or row.get("winner_name") or "")


def _winner_side(row: dict[str, Any]) -> str:
    winner = row.get("winner_entrant_id")
    if winner and row.get("entrant1_id") and int(winner) == int(row["entrant1_id"]):
        return "a"
    if winner and row.get("entrant2_id") and int(winner) == int(row["entrant2_id"]):
        return "b"
    name = str(row.get("winner_name") or "")
    if name and name == str(row.get("player1_name") or ""):
        return "a"
    if name and name == str(row.get("player2_name") or ""):
        return "b"
    return ""


def _sides(row: dict[str, Any], entrants: dict[int, dict[str, Any]]) -> dict[str, Any]:
    a_entry, a_team = _side_ids(row.get("entrant1_id"), entrants)
    b_entry, b_team = _side_ids(row.get("entrant2_id"), entrants)
    return {
        "side_a_entry_id": a_entry,
        "side_a_team_id": a_team,
        "side_a_name": str(row.get("player1_name") or ""),
        "side_b_entry_id": b_entry,
        "side_b_team_id": b_team,
        "side_b_name": str(row.get("player2_name") or ""),
        "winner_side": _winner_side(row),
        "winner_name": _winner_name(row),
    }


def _match_from_row(
    row: dict[str, Any], labels: dict[int, str], groups: dict[int, str], courts: dict[str, str],
    entrants: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    ended = row.get("finished_at") or (row.get("updated_at") if row.get("status") == "finished" else "")
    return {
        "tournament_id": int(row["tournament_id"]),
        "match_id": int(row["id"]),
        "category": match_category(row, labels, groups),
        "phase": str(row.get("phase") or ""),
        "round": match_round(row),
        "group": match_group_name(row, groups),
        **_sides(row, entrants),
        "sets": set_details(row.get("sets_history")),
        "sets_text": sets_text(row.get("sets_history")),
        "ended": ended_word(row.get("finish_reason")),
        "court": court_label(row.get("court_id"), courts),
        "started_at": utc_stamp(row.get("started_at") or row.get("created_at")),
        "ended_at": utc_stamp(ended),
        "status": str(row.get("status") or ""),
    }


def _bye_or_slot(slot: dict[str, Any], labels: dict[int, str], entrants: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    first, second = slot.get("player1_name"), slot.get("player2_name")
    one_side = bool(first) ^ bool(second)
    typed = bool(slot.get("winner_name") or slot.get("score_summary"))
    if not one_side and not typed:
        return None
    winner = slot.get("winner_name") or (first or second or "")
    ended = "bye" if one_side else ended_word(slot.get("finish_reason"))
    named = {**slot, "winner_name": winner}
    return {
        "tournament_id": int(slot["tournament_id"]),
        "match_id": "",
        "category": labels.get(int(slot["category_id"]), "") if slot.get("category_id") else match_category(slot, labels, {}),
        "phase": str(slot.get("phase") or ""),
        "round": match_round(slot),
        "group": "",
        **_sides(named, entrants),
        "sets": [],
        "sets_text": str(slot.get("score_summary") or ""),
        "ended": ended,
        "court": "",
        "started_at": "",
        "ended_at": "",
        "status": "finished" if (one_side or typed) else "",
    }


def _pair_key(row: dict[str, Any]) -> tuple:
    ids = frozenset(item for item in (row.get("entrant1_id"), row.get("entrant2_id")) if item)
    names = frozenset(str(item or "") for item in (row.get("player1_name"), row.get("player2_name")))
    return (int(row["tournament_id"]), str(row.get("phase") or ""), ids or names)


def _match_rows(tournament_id: int, loaded: dict[str, Any], labels: dict[int, str]) -> list[dict[str, Any]]:
    groups = {int(row["id"]): str(row["name"] or "") for row in _by_tournament(loaded["groups"], tournament_id)}
    courts = {str(row["kort_id"]): str(row.get("name") or row["kort_id"]) for row in _by_tournament(loaded["courts"], tournament_id)}
    entrants = _entrant_map(loaded)
    matches = [_match_from_row(row, labels, groups, courts, entrants) for row in _by_tournament(loaded["matches"], tournament_id)]
    seen = {_pair_key(row) for row in _by_tournament(loaded["matches"], tournament_id)}
    for slot in _by_tournament(loaded["knockout"], tournament_id):
        extra = _bye_or_slot(slot, labels, entrants)
        if extra is None:
            continue
        if _pair_key(slot) in seen and extra["ended"] != "bye":
            continue
        if extra["ended"] == "bye":
            already = any(
                item["phase"] == extra["phase"] and {item["side_a_name"], item["side_b_name"]} == {extra["side_a_name"], extra["side_b_name"]}
                for item in matches
            )
            if already:
                continue
        matches.append(extra)
        seen.add(_pair_key(slot))
    matches.sort(key=lambda row: (str(row["started_at"]), str(row["match_id"])))
    return matches


def build_export(series_id: int) -> dict[str, Any] | None:
    loaded = load_series_export(series_id)
    if loaded is None:
        return None
    restricted = _restricted_ids(loaded)
    exported_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    tournaments = []
    counts = {"tournaments": 0, "players": 0, "matches": 0, "placings": 0}
    for tournament in loaded["tournaments"]:
        tid = int(tournament["id"])
        categories = [str(row["label"]) for row in _by_tournament(loaded["categories"], tid)]
        labels = {int(row["id"]): str(row["label"]) for row in _by_tournament(loaded["categories"], tid)}
        players = _player_rows(tid, loaded, restricted)
        matches = _match_rows(tid, loaded, labels)
        placings = placing_rows(tournament, loaded)
        public = int(tournament.get("is_public") or 0) == 1
        tournaments.append({
            "id": tid,
            "name": str(tournament.get("name") or ""),
            "start_date": str(tournament.get("start_date") or ""),
            "end_date": str(tournament.get("end_date") or ""),
            "city": str(tournament.get("city") or ""),
            "country": str(tournament.get("country") or ""),
            "tier": str(tournament.get("tier") or ""),
            "categories": categories,
            "is_public": public,
            "players": players,
            "matches": matches,
            "placings": placings,
        })
        counts["tournaments"] += 1
        counts["players"] += len(players)
        counts["matches"] += len(matches)
        counts["placings"] += len(placings)
    return {
        "format_version": FORMAT_VERSION,
        "exported_at": exported_at,
        "series": {"name": str(loaded.get("name") or ""), "slug": str(loaded.get("slug") or "")},
        "tournaments": tournaments,
        "counts": counts,
    }
