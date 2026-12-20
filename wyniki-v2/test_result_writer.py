"""A finished result lands on the same rows from every office entry point.

Office create, office correction and the office HTTP handler each validate,
then call the one writer. The bracket, the schedule, the group membership and
the match row (apart from ids and timestamps) do not depend on which door was
used.
"""
from __future__ import annotations

import pytest
from werkzeug.security import generate_password_hash

from wyniki import database
from wyniki.database.connection import db_conn

ADA = "Ada Testowa"
EWA = "Ewa Probna"
NINA = "Nina Wzorcowa"
GROUP = "B1 — Grupa A"
SETS = [
    {"player1_games": 4, "player2_games": 1},
    {"player1_games": 4, "player2_games": 2},
]
FIRST_ROUND = {
    (ADA, EWA): ADA,
    (ADA, NINA): ADA,
    (EWA, NINA): EWA,
}

# Ids and clocks differ per tournament. The result itself does not.
_DROP = {
    "id", "created_at", "updated_at", "finished_at", "started_at",
    "sort_order", "day_date", "scheduled_time",
}
# A new knockout result stores the winner and leaves the phase codes empty.
# A correction of a normal score leaves the winner column empty and fills the codes.
# Both are the previous writes; the bracket row is the same either way.
_KNOCKOUT_SPLIT = {"winner_name", "winner_entrant_id", "stage", "draw", "round", "phase_coded"}


def _present(value):
    if value in (None, "", 0):
        return None
    return 1


def _cell(key, value):
    if key in _DROP:
        return None
    if key == "match_id":
        return _present(value)
    if key.endswith("_id"):
        return _present(value)
    if key == "court_id" and isinstance(value, str) and value.startswith("office-"):
        return "office"
    if key == "kort_id" and isinstance(value, str) and value.startswith("office-"):
        return "office"
    return value


def _table(conn, sql: str, tournament_id: int) -> list[tuple]:
    rows = []
    for row in conn.execute(sql, (tournament_id,)):
        item = tuple(sorted((key, _cell(key, row[key])) for key in row.keys() if key not in _DROP))
        rows.append(item)
    rows.sort(key=repr)
    return rows


def _snapshot(tournament_id: int) -> dict[str, list]:
    with db_conn() as conn:
        return {
            "matches": _table(
                conn,
                "SELECT * FROM matches WHERE tournament_id = ?",
                tournament_id,
            ),
            "bracket_knockout": _table(
                conn,
                "SELECT * FROM bracket_knockout WHERE tournament_id = ?",
                tournament_id,
            ),
            "tournament_schedule": _table(
                conn,
                "SELECT * FROM tournament_schedule WHERE tournament_id = ?",
                tournament_id,
            ),
            "bracket_group_players": _table(
                conn,
                """
                SELECT gp.* FROM bracket_group_players gp
                JOIN bracket_groups g ON g.id = gp.group_id
                WHERE g.tournament_id = ?
                """,
                tournament_id,
            ),
        }


def _stale(payload: dict) -> dict:
    generation = payload.get("knockout_generation") or {}
    return {
        "knockout_stale": payload.get("knockout_stale", False),
        "status": generation.get("status"),
        "reason": generation.get("reason"),
        "generation_stale": generation.get("knockout_stale", False),
    }


def _deactivate() -> None:
    with db_conn() as conn:
        conn.execute("UPDATE tournaments SET active = 0, is_simulation = 0")
        conn.commit()


def _cup(name: str) -> int:
    _deactivate()
    return database.insert_tournament(
        name, "2026-08-01", "2026-08-03", active=True,
        office_password_hash=generate_password_hash("office"),
    )


def _players(tournament_id: int, names: tuple[str, ...]) -> list[int]:
    return [
        database.insert_player(
            tournament_id, name, "B1", "PL",
            first_name=name.split()[0], last_name=name.split()[1], gender="F",
        )
        for name in names
    ]


def _group(tournament_id: int, names: tuple[str, ...]) -> int:
    category = database.insert_tournament_category(tournament_id, label="B1")
    database.save_bracket_groups(tournament_id, [{
        "name": GROUP,
        "players": _players(tournament_id, names),
        "tournament_category_id": category["id"],
    }])
    database.ensure_group_schedule_entries(tournament_id)
    return int(database.fetch_bracket_groups(tournament_id)[0]["id"])


def _sets_for(winner: str, left: str) -> list[dict[str, int]]:
    return SETS if winner == left else [
        {"player1_games": games_b, "player2_games": games_a}
        for games_a, games_b in ((4, 1), (4, 2))
    ]


def _payload(kind: str, group_id: int | None, slot: dict | None) -> dict:
    if kind == "walkover":
        return {
            "group_id": group_id,
            "player1_name": ADA,
            "player2_name": EWA,
            "walkover": True,
            "winner_name": EWA,
        }
    if kind == "knockout":
        assert slot is not None
        return {
            "knockout_slot_id": slot["id"],
            "player1_name": slot["player1_name"],
            "player2_name": slot["player2_name"],
            "phase": slot["phase"],
            "sets": SETS,
        }
    if kind == "rematch":
        return {
            "group_id": group_id,
            "player1_name": ADA,
            "player2_name": EWA,
            "phase": database.GROUP_REMATCH_PHASE,
            "sets": _sets_for(EWA, ADA),
        }
    return {
        "group_id": group_id,
        "player1_name": ADA,
        "player2_name": EWA,
        "sets": SETS,
    }


def _seed_first_round(app, tournament_id: int, group_id: int) -> None:
    from wyniki.services.office_result_create import _create_office_group_match

    with app.app_context():
        for (left, right), winner in FIRST_ROUND.items():
            created, status = _create_office_group_match(tournament_id, {
                "group_id": group_id,
                "player1_name": left,
                "player2_name": right,
                "sets": _sets_for(winner, left),
            })
            assert status == 201, created
    database.seed_knockout_rematch_for_groups(tournament_id, [group_id])


def _shell(app, tournament_id: int, player1: str, player2: str, phase: str, group_id: int | None) -> int:
    from wyniki.db_models import Match, db

    with app.app_context():
        match = Match(
            court_id=f"office-{tournament_id}",
            player1_name=player1,
            player2_name=player2,
            status="in_progress",
            tournament_id=tournament_id,
            bracket_group_id=group_id,
            phase=phase,
            created_at="2026-08-01T09:00:00",
            updated_at="2026-08-01T09:00:00",
        )
        db.session.add(match)
        db.session.commit()
        return int(match.id)


def _prepare(app, kind: str) -> tuple[int, int | None, dict | None, dict]:
    if kind == "knockout":
        tournament_id = _cup(f"Writer {kind}")
        _players(tournament_id, (ADA, EWA))
        database.save_bracket_knockout(tournament_id, [{
            "phase": "B1 — Finał",
            "position": 1,
            "player1_name": ADA,
            "player2_name": EWA,
        }])
        database.ensure_knockout_schedule_entries(tournament_id)
        slot = database.fetch_bracket_knockout(tournament_id)[0]
        return tournament_id, None, slot, _payload(kind, None, slot)
    names = (ADA, EWA) if kind != "rematch" else (ADA, EWA, NINA)
    tournament_id = _cup(f"Writer {kind}")
    group_id = _group(tournament_id, names)
    if kind == "rematch":
        _seed_first_round(app, tournament_id, group_id)
    return tournament_id, group_id, None, _payload(kind, group_id, None)


def _phase_of(kind: str, slot: dict | None) -> str:
    if kind == "knockout":
        assert slot is not None
        return str(slot["phase"])
    if kind == "rematch":
        return database.GROUP_REMATCH_PHASE
    return database.GROUP_PHASE


def _play(app, kind: str, entry: str) -> tuple[dict, dict]:
    from wyniki.services.office_result_create import (
        _create_office_group_match,
        _create_office_knockout_match,
    )
    from wyniki.services.office_result_edit import _update_office_match

    tournament_id, group_id, slot, payload = _prepare(app, kind)
    players = (payload["player1_name"], payload["player2_name"])
    if entry == "office_create":
        with app.app_context():
            if kind == "knockout":
                body, status = _create_office_knockout_match(tournament_id, payload)
            else:
                body, status = _create_office_group_match(tournament_id, payload)
        assert status == 201, body
    elif entry == "office_correction":
        match_id = _shell(app, tournament_id, players[0], players[1], _phase_of(kind, slot), group_id)
        with app.app_context():
            body = _update_office_match(tournament_id, match_id, payload)
    else:
        client = app.test_client()
        token = client.post("/api/office/1/auth", json={"password": "office"}).get_json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        if entry == "api_create":
            route = "/api/office/1/knockout-matches" if kind == "knockout" else "/api/office/1/group-matches"
            response = client.post(route, headers=headers, json=payload)
            assert response.status_code == 201, response.get_json()
            body = response.get_json()
        else:
            match_id = _shell(app, tournament_id, players[0], players[1], _phase_of(kind, slot), group_id)
            response = client.put(f"/api/office/1/matches/{match_id}", headers=headers, json=payload)
            assert response.status_code == 200, response.get_json()
            body = response.get_json()
    return _snapshot(tournament_id), _stale(body)


def _without(rows: list[tuple], skip: set[str]) -> list[tuple]:
    return [tuple((key, value) for key, value in row if key not in skip) for row in rows]


@pytest.mark.parametrize("kind", ["group", "knockout", "rematch", "walkover"])
def test_entry_points_agree(full_app_with_temp_db, kind):
    """Office create, office correction and both HTTP handlers leave the same rows."""
    doors = ("office_create", "office_correction", "api_create", "api_correction")
    played = {entry: _play(full_app_with_temp_db, kind, entry) for entry in doors}
    snapshots = {entry: played[entry][0] for entry in doors}
    flags = {entry: played[entry][1] for entry in doors}

    assert snapshots["api_create"] == snapshots["office_create"]
    assert snapshots["api_correction"] == snapshots["office_correction"]
    assert flags["api_create"] == flags["office_create"]
    assert flags["api_correction"] == flags["office_correction"]
    assert flags["office_correction"] == flags["office_create"]

    created = snapshots["office_create"]
    corrected = snapshots["office_correction"]
    if kind == "knockout":
        assert _without(created["matches"], _KNOCKOUT_SPLIT) == _without(corrected["matches"], _KNOCKOUT_SPLIT)
        assert created["matches"][0] and dict(created["matches"][0])["winner_name"] == ADA
        assert dict(created["matches"][0])["phase_coded"] is None
        assert dict(corrected["matches"][0])["winner_name"] is None
        assert dict(corrected["matches"][0])["phase_coded"] == "B1 — Finał"
        for table in ("bracket_knockout", "tournament_schedule", "bracket_group_players"):
            assert corrected[table] == created[table]
        return

    assert corrected == created
