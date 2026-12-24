"""Final places for a series export: external bands, or the public profile finish."""
from __future__ import annotations

from typing import Any

from ..database.bracket_standings import _compute_standings
from ..database.table_order import DEFAULT_TABLE_ORDER
from .profile_place import finish_of
from .profile_subject import ProfileSubject
from .series_export_score import set_details


def _subject(entry: dict[str, Any], extra_ids: set[int] | None = None) -> ProfileSubject:
    entry_id = int(entry["id"])
    ids = {entry_id, *(extra_ids or ())}
    name = str(entry.get("name") or f"{entry.get('first_name') or ''} {entry.get('last_name') or ''}").strip()
    return ProfileSubject(
        id=entry_id,
        full_name=name,
        first_name=str(entry.get("first_name") or ""),
        last_name=str(entry.get("last_name") or ""),
        gender=str(entry.get("gender") or ""),
        category=str(entry.get("category") or ""),
        country=str(entry.get("country") or ""),
        global_id=entry.get("global_player_id"),
        entrant_ids=ids,
    )


def bracket_for(tournament: dict[str, Any], loaded: dict[str, Any]) -> dict[str, Any]:
    """The public bracket shape, built from the batch already loaded."""
    tid = int(tournament["id"])
    members_by_group: dict[int, list[tuple[str, int | None]]] = {}
    for row in loaded["group_members"]:
        members_by_group.setdefault(int(row["group_id"]), []).append((row["player_name"], row["entrant_id"]))
    matches = [row for row in loaded["matches"] if int(row["tournament_id"]) == tid and row.get("status") == "finished"]
    groups = []
    for group in loaded["groups"]:
        if int(group["tournament_id"]) != tid:
            continue
        members = members_by_group.get(int(group["id"]), [])
        ids = {entrant for _name, entrant in members if entrant}
        group_matches = [
            match for match in matches
            if match.get("entrant1_id") in ids and match.get("entrant2_id") in ids
            and match.get("entrant1_id") != match.get("entrant2_id")
        ]
        standings, match_results = _compute_standings(members, group_matches, tournament.get("table_order") or DEFAULT_TABLE_ORDER)
        groups.append({
            "id": group["id"],
            "name": group["name"],
            "play_format": group.get("play_format"),
            "players": [{"name": name, "entrant_id": entrant} for name, entrant in members],
            "standings": standings,
            "matches": match_results,
        })
    knockout: dict[str, list[dict[str, Any]]] = {}
    finished = {
        (frozenset((match.get("entrant1_id"), match.get("entrant2_id"))), match.get("phase")): match
        for match in matches if match.get("entrant1_id") and match.get("entrant2_id")
    }
    for slot in loaded["knockout"]:
        if int(slot["tournament_id"]) != tid:
            continue
        item = {
            "position": slot["position"],
            "stage": slot.get("stage"),
            "draw": slot.get("draw"),
            "round": slot.get("round"),
            "category_id": slot.get("category_id"),
            "player1": slot.get("player1_name"),
            "player2": slot.get("player2_name"),
            "entrant1_id": slot.get("entrant1_id"),
            "entrant2_id": slot.get("entrant2_id"),
            "winner": slot.get("winner_name"),
            "winner_entrant_id": slot.get("winner_entrant_id"),
            "score": slot.get("score_summary"),
            "finish_reason": slot.get("finish_reason"),
            "sets": None,
        }
        pair = frozenset((slot.get("entrant1_id"), slot.get("entrant2_id")))
        found = finished.get((pair, slot.get("phase"))) or finished.get((pair, None))
        if found is None:
            found = next((match for key, match in finished.items() if key[0] == pair), None)
        if found:
            item["winner"] = found.get("winner_name") or item["winner"]
            item["winner_entrant_id"] = found.get("winner_entrant_id") or item["winner_entrant_id"]
            item["sets"] = set_details(found.get("sets_history"))
            item["finish_reason"] = found.get("finish_reason") or item["finish_reason"]
        knockout.setdefault(str(slot.get("phase") or ""), []).append(item)
    return {
        "tournament": {"id": tid, "name": tournament.get("name"), "table_order": tournament.get("table_order")},
        "groups": groups,
        "knockout": knockout,
    }


def placing_rows(tournament: dict[str, Any], loaded: dict[str, Any]) -> list[dict[str, Any]]:
    tid = int(tournament["id"])
    entries = [row for row in loaded["entries"] if int(row["tournament_id"]) == tid]
    teams = [row for row in loaded["teams"] if int(row["tournament_id"]) == tid]
    if int(tournament.get("results_external") or 0) == 1:
        bands = {
            int(row["player_id"]): str(row["band"] or "")
            for row in loaded["placings"] if int(row["tournament_id"]) == tid
        }
        rows = []
        for entry in entries:
            band = bands.get(int(entry["id"]), "")
            if not band:
                continue
            rows.append({
                "tournament_id": tid,
                "category": str(entry.get("category") or ""),
                "place": band,
                "entry_id": int(entry["id"]),
                "team_id": "",
                "name": str(entry.get("name") or ""),
            })
        return rows
    bracket = bracket_for(tournament, loaded)
    team_of_player = {}
    for team in teams:
        team_of_player[int(team["player1_id"])] = team
        team_of_player[int(team["player2_id"])] = team
    seen_teams: set[int] = set()
    rows = []
    for entry in entries:
        team = team_of_player.get(int(entry["id"]))
        extra = {int(team["id"])} if team else set()
        _medal, _phase, place = finish_of(bracket, _subject(entry, extra))
        if place is None:
            continue
        if team:
            team_id = int(team["id"])
            if team_id in seen_teams:
                continue
            seen_teams.add(team_id)
            rows.append({
                "tournament_id": tid,
                "category": str(entry.get("category") or ""),
                "place": place,
                "entry_id": "",
                "team_id": team_id,
                "name": str(team.get("display_name") or ""),
            })
            continue
        rows.append({
            "tournament_id": tid,
            "category": str(entry.get("category") or ""),
            "place": place,
            "entry_id": int(entry["id"]),
            "team_id": "",
            "name": str(entry.get("name") or ""),
        })
    def _order(row: dict[str, Any]) -> tuple:
        place = row["place"]
        number = int(place) if isinstance(place, int) or str(place).isdigit() else 99
        return (str(row["category"]), number, str(row["name"]))

    rows.sort(key=_order)
    return rows
