"""Final places for a series export: external bands, or the public profile finish."""
from __future__ import annotations

from typing import Any

from ..database.bracket_standings import _compute_standings
from ..database.table_order import DEFAULT_TABLE_ORDER
from .phase_codes import phase_fields
from .profile_place import finish_of
from .profile_subject import ProfileSubject
from .series_export_score import set_details


def _subject(entry: dict[str, Any], entrant_ids: set[int], category: str) -> ProfileSubject:
    name = str(entry.get("name") or f"{entry.get('first_name') or ''} {entry.get('last_name') or ''}").strip()
    return ProfileSubject(
        id=int(entry["id"]),
        full_name=name,
        first_name=str(entry.get("first_name") or ""),
        last_name=str(entry.get("last_name") or ""),
        gender=str(entry.get("gender") or ""),
        category=category,
        country=str(entry.get("country") or ""),
        global_id=entry.get("global_player_id"),
        entrant_ids=entrant_ids,
    )


def _is_group_match(match: dict[str, Any]) -> bool:
    """Two members of a group may meet again in the knockout; that match is not in the table."""
    code = phase_fields(match.get("phase"), match)
    return code["stage"] == "group" and code["draw"] == "main"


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
            and match.get("entrant1_id") != match.get("entrant2_id") and _is_group_match(match)
        ]
        standings, match_results = _compute_standings(members, group_matches, tournament.get("table_order") or DEFAULT_TABLE_ORDER)
        groups.append({
            "id": group["id"],
            "name": group["name"],
            "play_format": group.get("play_format"),
            "players": [{"name": name, "entrant_id": entrant} for name, entrant in members],
            "standings": standings,
            "matches": match_results,
            "decided": group_matches,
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


def _labels(tournament_id: int, loaded: dict[str, Any]) -> dict[int, str]:
    return {
        int(row["id"]): str(row["label"] or "")
        for row in loaded["categories"] if int(row["tournament_id"]) == tournament_id
    }


def _entrant_of_player(loaded: dict[str, Any], player_id: int) -> int | None:
    for row in loaded.get("entrants") or []:
        if row.get("player_id") and int(row["player_id"]) == player_id:
            return int(row["id"])
    return None


def _entrant_of_team(loaded: dict[str, Any], team_id: int) -> int | None:
    for row in loaded.get("entrants") or []:
        if row.get("team_id") and int(row["team_id"]) == team_id:
            return int(row["id"])
    return None


def _category_for_entrant(tournament_id: int, loaded: dict[str, Any], entrant_id: int | None, labels: dict[int, str]) -> str:
    if not entrant_id:
        return ""
    groups = {int(row["id"]): row for row in loaded["groups"] if int(row["tournament_id"]) == tournament_id}
    for member in loaded["group_members"]:
        if member.get("entrant_id") and int(member["entrant_id"]) == entrant_id:
            group = groups.get(int(member["group_id"]))
            if group and group.get("tournament_category_id") and int(group["tournament_category_id"]) in labels:
                return labels[int(group["tournament_category_id"])]
            if group:
                return str(group.get("name") or "").split(" — ")[0].strip()
    for slot in loaded["knockout"]:
        if int(slot["tournament_id"]) != tournament_id:
            continue
        if entrant_id not in {slot.get("entrant1_id"), slot.get("entrant2_id")}:
            continue
        if slot.get("category_id") and int(slot["category_id"]) in labels:
            return labels[int(slot["category_id"])]
        phase = str(slot.get("phase") or "")
        if " — " in phase:
            return phase.split(" — ")[0].strip()
    return ""


def placing_rows(tournament: dict[str, Any], loaded: dict[str, Any]) -> list[dict[str, Any]]:
    tid = int(tournament["id"])
    entries = [row for row in loaded["entries"] if int(row["tournament_id"]) == tid]
    teams = [row for row in loaded["teams"] if int(row["tournament_id"]) == tid]
    labels = _labels(tid, loaded)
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
            entrant = _entrant_of_player(loaded, int(entry["id"]))
            rows.append({
                "tournament_id": tid,
                "category": _category_for_entrant(tid, loaded, entrant, labels),
                "place": band,
                "entry_id": int(entry["id"]),
                "team_id": "",
                "name": str(entry.get("name") or ""),
            })
        return rows
    bracket = bracket_for(tournament, loaded)
    rows = []
    for entry in entries:
        entrant = _entrant_of_player(loaded, int(entry["id"]))
        category = _category_for_entrant(tid, loaded, entrant, labels)
        _medal, _phase, place = finish_of(bracket, _subject(entry, {entrant} if entrant else set(), category))
        if place is None:
            continue
        rows.append({
            "tournament_id": tid,
            "category": category,
            "place": place,
            "entry_id": int(entry["id"]),
            "team_id": "",
            "name": str(entry.get("name") or ""),
        })
    by_id = {int(row["id"]): row for row in entries}
    for team in teams:
        entrant = _entrant_of_team(loaded, int(team["id"]))
        category = labels.get(int(team["category_id"]), "") if team.get("category_id") else ""
        if not category:
            category = _category_for_entrant(tid, loaded, entrant, labels)
        stand_in = by_id.get(int(team["player1_id"])) or {"id": team["player1_id"], "name": team.get("display_name")}
        _medal, _phase, place = finish_of(
            bracket, _subject(stand_in, {entrant} if entrant else set(), category), pairs=True,
        )
        if place is None:
            continue
        rows.append({
            "tournament_id": tid,
            "category": category,
            "place": place,
            "entry_id": "",
            "team_id": int(team["id"]),
            "name": str(team.get("display_name") or ""),
        })

    def _order(row: dict[str, Any]) -> tuple:
        place = row["place"]
        number = int(place) if isinstance(place, int) or str(place).isdigit() else 99
        return (str(row["category"]), number, str(row["name"]))

    rows.sort(key=_order)
    return rows
