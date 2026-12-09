"""Auto-placement of chosen categories only, with courts kept for a category."""
from werkzeug.security import generate_password_hash

from wyniki.services import auto_scheduler as sched
from wyniki.services import selective_schedule as selective


def _config():
    return sched.build_default_config([{"kort_id": f"c{n}", "display_order": n} for n in range(1, 5)])


def _match(match_id, category, p1, p2, sort_order=0):
    return {"id": match_id, "category_name": category, "phase": "Grupowa",
            "player1_name": p1, "player2_name": p2, "sort_order": sort_order}


def test_category_key_drops_group_suffix_and_case():
    assert selective.category_key("B4 Mężczyźni — Grupa A") == "b4 mężczyźni"
    assert selective.normalize_categories(["B1 Kobiety", " ", None]) == {"b1 kobiety"}
    assert selective.normalize_categories("B1") == set()


def test_entry_selected_takes_every_category_when_none_chosen():
    entry = {"category_name": "B3 Kobiety — Grupa B"}
    assert selective.entry_selected(entry, set())
    assert selective.entry_selected(entry, {"b3 kobiety"})
    assert not selective.entry_selected(entry, {"b1 kobiety"})


def test_normalize_category_courts_keeps_known_courts_of_chosen_categories():
    raw = {"B1 Kobiety": ["c2", "zz"], "B3 Kobiety": ["c1"], "B4": "c3", "": ["c1"]}
    kept = selective.normalize_category_courts(raw, ["c1", "c2", "c3"], {"b1 kobiety"})
    assert kept == {"b1 kobiety": ["c2"]}


def test_a_kept_court_is_used_by_its_category_only():
    config = _config()
    config["category_court_ids"] = {"b3 kobiety": ["c2"]}
    matches = [
        _match(1, "B3 Kobiety", "A", "B", 1),
        _match(2, "B3 Kobiety", "C", "D", 2),
        _match(3, "B4 Mężczyźni", "E", "F", 1),
        _match(4, "B4 Mężczyźni", "G", "H", 2),
        _match(5, "B4 Mężczyźni", "I", "J", 3),
    ]
    by_id = {p["match"]["id"]: p for p in sched.place_matches(matches, config, "2026-06-10")}
    assert {by_id[1]["court_id"], by_id[2]["court_id"]} == {"c2"}
    assert [by_id[1]["scheduled_time"], by_id[2]["scheduled_time"]] == ["09:30", "10:30"]
    assert {by_id[n]["court_id"] for n in (3, 4, 5)} == {"c1", "c3"}


def test_b1_keeps_its_special_court_unless_another_category_took_it():
    config = _config()
    config["category_court_ids"] = {"b3 kobiety": ["c1"]}
    placement = sched.place_matches([_match(1, "B1 Mężczyźni", "A", "B")], config, "2026-06-10")[0]
    assert placement["court_id"] == "c4"
    assert placement["scheduled_time"] == "09:30"


def test_a_category_with_no_free_court_stays_unplaced():
    config = _config()
    config["court_ids"] = ["c1"]
    config["b1_court_ids"] = []
    config["category_courts"] = {}
    config["category_court_ids"] = {"b3 kobiety": ["c1"]}
    placements = sched.place_matches(
        [_match(1, "B3 Kobiety", "A", "B"), _match(2, "B4 Mężczyźni", "C", "D")], config, "2026-06-10"
    )
    by_id = {p["match"]["id"]: p for p in placements}
    assert by_id[1]["court_id"] == "c1"
    assert by_id[2]["court_id"] is None


def test_fill_gaps_uses_free_slots_between_fixed_matches():
    config = _config()
    config["court_ids"] = ["c1"]
    config["b1_court_ids"] = []
    config["category_courts"] = {}
    fixed = [
        {"match": _match(90, "B4 Mężczyźni", "X", "Y"), "court_id": "c1", "scheduled_time": "10:30"},
        {"match": _match(91, "B4 Mężczyźni", "Z", "W"), "court_id": "c1", "scheduled_time": "12:30"},
    ]
    matches = [_match(1, "B3 Kobiety", "A", "B", 1), _match(2, "B3 Kobiety", "C", "D", 2)]
    by_id = {p["match"]["id"]: p for p in sched.place_matches(matches, config, "2026-06-10", fixed, fill_gaps=True)}
    assert by_id[1]["scheduled_time"] == "09:30"
    assert by_id[2]["scheduled_time"] == "11:30"
    # without fill_gaps the court starts after its last fixed match
    late = sched.place_matches(matches, config, "2026-06-10", fixed)
    assert late[0]["scheduled_time"] == "13:30"


def test_generate_places_only_the_chosen_categories(full_app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament(
        "Selective Cup", "2026-06-10", "2026-06-10", active=True,
        office_password_hash=generate_password_hash("pick"),
    )
    database.create_tournament_courts(tournament_id, 3)
    groups = []
    for label in ("B3 Kobiety", "B4 Mężczyźni"):
        ids = [
            database.insert_player(tournament_id, f"{label} {n}", label[:2], "PL", first_name=label, last_name=str(n))
            for n in range(3)
        ]
        groups.append({"name": f"{label} — Grupa A", "players": ids})
    database.save_bracket_groups(tournament_id, groups)

    client = full_app_with_temp_db.test_client()
    token = client.post("/api/office/1/auth", json={"password": "pick"}).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    courts = [court["kort_id"] for court in client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["courts"]]

    response = client.post("/api/office/1/autoschedule/generate", headers=headers, json={
        "mode": "day", "day_date": "2026-06-10", "phases": ["group"],
        "categories": ["B3 Kobiety"], "category_court_ids": {"B3 Kobiety": [courts[1]]},
    })
    assert response.status_code == 200
    placements = response.get_json()["placements"]
    assert placements and all(p["category_name"].startswith("B3 Kobiety") for p in placements)
    assert {p["court_id"] for p in placements} == {courts[1]}

    saved = client.get("/api/office/1/autoschedule/config", headers=headers).get_json()["config"]
    assert saved["selective_plan"]["categories"] == ["B3 Kobiety"]
    assert "category_court_ids" not in saved
