"""Player import asks Gemini only on request, and only about unclear name lines."""
from __future__ import annotations

import json
import re
import secrets

import pytest
from lifecycle_helpers import app_with_temp_db  # noqa: F401

from wyniki.api.player_import_ai_payload import build_import_ai_lines, clean_import_line_for_ai

API_KEY = "test-key-" + secrets.token_hex(4)
PASSWORD = secrets.token_urlsafe(12)


def _gemini_body(players):
    return {
        "candidates": [
            {"content": {"parts": [{"text": json.dumps({"players": players})}]}}
        ]
    }


def _prompt_lines(request_json):
    text = request_json["contents"][0]["parts"][0]["text"]
    marker = "Lines:\n"
    assert marker in text
    return json.loads(text.split(marker, 1)[1]), text


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@pytest.fixture()
def tournament(app_with_temp_db):
    from wyniki import database

    return database.insert_tournament("Import AI Cup", "2026-05-22", "2026-05-24", active=True)


def _enable_ai(monkeypatch):
    from wyniki.api import player_import_ai
    from wyniki.config import settings

    monkeypatch.setattr(settings, "import_players_ai_api_key", API_KEY)
    monkeypatch.setattr(settings, "import_players_ai_model", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "import_players_ai_timeout_seconds", 5)
    return player_import_ai


def test_clean_line_strips_category_contacts_and_dates_in_many_forms():
    samples = [
        "Ostrowska B1 mira@example.org 500600700 12.03.1990 https://example.org/x",
        "Ostrowska b 2 M",
        "Ostrowska B1K",
        "Ostrowska B3M DE",
        "B2 Kobiet Ostrowska",
        "Ostrowska B3/4 +48 501 202 303 1991-04-05",
    ]
    for raw in samples:
        cleaned = clean_import_line_for_ai(raw)
        lowered = cleaned.lower()
        assert "b1" not in lowered
        assert "b2" not in lowered
        assert "b3" not in lowered
        assert "mira@example.org" not in lowered
        assert "500600700" not in cleaned
        assert "501" not in cleaned
        assert "1990" not in cleaned
        assert "1991" not in cleaned
        assert "http" not in lowered
        assert "example.org" not in lowered
        assert "Ostrowska" in cleaned


def test_parsed_messy_unclear_line_is_sanitized_before_the_payload():
    players = [
        {
            "line_number": 1,
            "raw_line": "Mira Ostrowska B1K PL",
            "first_name": "Mira",
            "last_name": "Ostrowska",
            "gender": "K",
            "country": "PL",
            "warnings": [],
        },
        {
            "line_number": 2,
            "raw_line": "Nowak B2 b 2 ewa@example.org 600700800 12.03.1990 https://example.org/x",
            "first_name": "",
            "last_name": "Nowak",
            "gender": "",
            "country": "",
            "warnings": ["Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska"],
        },
        {
            "line_number": 3,
            "raw_line": "Piotr Lis B3M DE",
            "first_name": "Piotr",
            "last_name": "Lis",
            "gender": "M",
            "country": "DE",
            "warnings": [],
        },
    ]
    payload = build_import_ai_lines(players)
    dumped = json.dumps(payload, ensure_ascii=False)
    assert [row["line_number"] for row in payload] == [2]
    for forbidden in ("Mira", "Ostrowska", "Piotr", "Lis", "B1", "B2", "B3", "b 2",
                      "ewa@example.org", "600700800", "12.03.1990", "https://", "category"):
        assert forbidden not in dumped


def test_payload_omits_clear_neighbours_and_empty_remainders():
    players = [
        {
            "line_number": 1,
            "raw_line": "Mira Ostrowska B1K PL",
            "first_name": "Mira",
            "last_name": "Ostrowska",
            "gender": "K",
            "country": "PL",
            "warnings": [],
        },
        {
            "line_number": 2,
            "raw_line": "Nowak B2 600700800 ewa@example.org",
            "first_name": "",
            "last_name": "Nowak",
            "gender": "K",
            "country": "",
            "warnings": ["Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska"],
        },
        {
            "line_number": 3,
            "raw_line": "B1K 12.03.1990 mira@example.org",
            "first_name": "",
            "last_name": "",
            "gender": "",
            "country": "",
            "warnings": ["Nie rozpoznano imienia i nazwiska"],
        },
    ]
    payload = build_import_ai_lines(players)
    assert payload == [{
        "line_number": 2,
        "line": "Nowak",
        "first_name": "",
        "last_name": "Nowak",
        "gender": "K",
        "country": "",
    }]
    dumped = json.dumps(payload)
    assert "Mira" not in dumped
    assert "B2" not in dumped
    assert "category" not in dumped
    assert "ewa@example.org" not in dumped


def test_default_preview_makes_no_gemini_call(app_with_temp_db, tournament, monkeypatch):
    module = _enable_ai(monkeypatch)
    calls = []
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: calls.append((a, k)))

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Nowak B1K\nPiotr Lis B2M DE"},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert calls == []
    assert payload["ai_offered"] is True
    assert payload["players"][0]["needs_ai"] is True
    assert payload["players"][1]["country"] == "DE"


def test_use_ai_must_be_a_strict_boolean(app_with_temp_db, tournament):
    client = app_with_temp_db.test_client()
    for value in ("true", 1, "1", None):
        response = client.post(
            f"/admin/api/tournaments/{tournament}/players/parse-import",
            json={"text": "Nowak B1K", "use_ai": value},
        )
        assert response.status_code == 400
        assert response.get_json()["error"] == "use_ai must be a boolean"


def test_ai_request_sends_only_unclear_lines_without_category_or_neighbours(
    app_with_temp_db, tournament, monkeypatch
):
    module = _enable_ai(monkeypatch)
    captured = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        captured["timeout"] = timeout
        return FakeResponse(_gemini_body([{
            "line_number": 2,
            "first_name": "Ewa",
            "last_name": "Nowak",
            "category": "B4",
            "gender": "K",
            "country": "PL",
            "notes": "split",
        }]))

    monkeypatch.setattr(module.requests, "post", fake_post)
    text = (
        "Mira Ostrowska B1K PL mira@example.org\n"
        "Nowak B2\n"
        "Piotr Lis B3M DE https://club.example/list"
    )
    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": text, "use_ai": True},
    )
    assert response.status_code == 200
    payload = response.get_json()
    lines, prompt = _prompt_lines(captured["json"])
    assert [row["line_number"] for row in lines] == [2]
    dumped = json.dumps(lines)
    for forbidden in ("Mira", "Ostrowska", "Piotr", "Lis", "B1", "B2", "B3",
                      "mira@example.org", "https://", "category"):
        assert forbidden not in dumped
    for forbidden in ("Mira", "Ostrowska", "Piotr", "Lis", "B1K", "B3M",
                      "mira@example.org", "https://club.example/list"):
        assert forbidden not in prompt
    assert "Source text" not in prompt
    assert "prefer PL" not in prompt
    assert "do not return a category" in prompt.lower()
    assert "do not guess a country" in prompt.lower()
    assert captured["headers"] == {"x-goog-api-key": API_KEY}
    assert API_KEY not in captured["url"]
    nowak = next(player for player in payload["players"] if player["line_number"] == 2)
    assert nowak["first_name"] == ""
    assert nowak["last_name"] == "Nowak"
    assert nowak["category"] == "B2"
    assert nowak["country"] == ""
    assert nowak["gender"] == "K"
    assert payload["ai_changed_count"] == 1


def test_country_from_the_answer_is_kept_only_when_it_was_in_the_line(
    app_with_temp_db, tournament, monkeypatch
):
    module = _enable_ai(monkeypatch)

    def fake_post(url, json=None, timeout=None, headers=None):
        return FakeResponse(_gemini_body([{
            "line_number": 1,
            "first_name": "Ewa",
            "last_name": "Nowak",
            "country": "PL",
        }]))

    monkeypatch.setattr(module.requests, "post", fake_post)
    client = app_with_temp_db.test_client()

    guessed = client.post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Nowak B1K", "use_ai": True},
    ).get_json()
    assert guessed["players"][0]["country"] == ""

    present = client.post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Nowak B1K DE", "use_ai": True},
    ).get_json()
    assert present["players"][0]["country"] == "DE"


def test_ai_failure_keeps_the_local_preview(app_with_temp_db, tournament, monkeypatch):
    module = _enable_ai(monkeypatch)

    def fake_post(*_args, **_kwargs):
        raise TimeoutError("slow")

    monkeypatch.setattr(module.requests, "post", fake_post)
    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Nowak B1K", "use_ai": True},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["players"][0]["last_name"] == "Nowak"
    assert payload["players"][0]["first_name"] == ""
    assert "Podgląd lokalny" in payload["ai_error"]
    assert payload["ai_changed_count"] == 0


def test_preview_players_keep_manual_edits_and_skip_fixed_lines(
    app_with_temp_db, tournament, monkeypatch
):
    module = _enable_ai(monkeypatch)
    captured = {}

    def fake_post(url, json=None, timeout=None, headers=None):
        captured["json"] = json
        return FakeResponse(_gemini_body([]))

    monkeypatch.setattr(module.requests, "post", fake_post)
    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={
            "text": "Nowak B1K\nLis B2M",
            "use_ai": True,
            "players": [
                {"line_number": 1, "first_name": "Ewa", "last_name": "Nowak", "category": "B1", "gender": "K", "country": ""},
                {"line_number": 2, "first_name": "", "last_name": "Lis", "category": "B2", "gender": "M", "country": ""},
            ],
        },
    )
    assert response.status_code == 200
    lines, _prompt = _prompt_lines(captured["json"])
    assert [row["line_number"] for row in lines] == [2]
    payload = response.get_json()
    assert payload["players"][0]["first_name"] == "Ewa"


def test_ai_use_logs_counts_without_names(app_with_temp_db, tournament, monkeypatch, caplog):
    module = _enable_ai(monkeypatch)
    monkeypatch.setattr(
        module.requests,
        "post",
        lambda *a, **k: FakeResponse(_gemini_body([{
            "line_number": 1, "first_name": "Ewa", "last_name": "Nowak",
        }])),
    )
    with caplog.at_level("INFO"):
        app_with_temp_db.test_client().post(
            f"/admin/api/tournaments/{tournament}/players/parse-import",
            json={"text": "Nowak B1K", "use_ai": True},
        )
    joined = " ".join(record.getMessage() for record in caplog.records)
    events = [record for record in caplog.records if "import_players_ai" in record.getMessage()]
    assert events
    assert "Nowak" not in joined
    assert "Ewa" not in joined


def test_local_parser_keeps_contact_and_date_lines_and_reports_skips(app_with_temp_db, tournament):
    from wyniki.api.player_import import _parse_import_players_text

    samples = [
        "Mira Ostrowska B2 K 1990-05-10 PL",
        "Mira Ostrowska B2 K tel. 600 700 800",
        "Mira Ostrowska, B2, kobieta, ur. 1990",
        "Mira Ostrowska - B2 - K",
        "Mira Ostrowska mira@example.com B2 K",
        "1. Mira Ostrowska B2 K",
    ]
    for raw in samples:
        players, skipped = _parse_import_players_text(raw)
        assert skipped == []
        assert players[0]["first_name"] == "Mira"
        assert players[0]["last_name"] == "Ostrowska"
        assert players[0]["category"] == "B2"
        assert players[0]["gender"] == "K"
    dated, _skipped = _parse_import_players_text(samples[0])
    assert dated[0]["country"] == "PL"

    club, skipped = _parse_import_players_text("OSTROWSKA Mira (Klub Test) B3K")
    assert skipped == []
    assert any("Niepewne imie lub nazwisko" in warning for warning in club[0]["warnings"])

    dashed, _skipped = _parse_import_players_text("Piotr Lis – Kot B2 M")
    assert dashed[0]["first_name"] == "Piotr"
    assert dashed[0]["last_name"] == "Lis-Kot"

    mixed = (
        "Dzień dobry\n"
        "Mira Ostrowska B2 K\n"
        "Podaję listę startową Mistrzostw Polski w Blind Tenisie 22-24.05.2026\n"
        "Piotr Lis B2 M"
    )
    players, skipped = _parse_import_players_text(mixed)
    assert [player["last_name"] for player in players] == ["Ostrowska", "Lis"]
    assert skipped == [1, 3]

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": mixed},
    )
    assert response.status_code == 200
    assert response.get_json()["skipped_lines"] == [1, 3]

    empty = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Dzień dobry\nPodaję listę startową"},
    )
    assert empty.status_code == 400


def test_payload_cleans_typed_names_before_sending():
    payload = build_import_ai_lines([{
        "line_number": 1,
        "raw_line": "Nowak B2",
        "first_name": "mira@example.com",
        "last_name": "Nowak tel. 600 700 800 B2",
        "gender": "",
        "country": "",
        "warnings": ["Jednoczlonowe nazwisko - sprawdz podzial imienia i nazwiska"],
    }])
    dumped = json.dumps(payload)
    assert payload[0]["first_name"] == ""
    assert payload[0]["last_name"] == "Nowak"
    assert "mira@example.com" not in dumped
    assert "600" not in dumped
    assert "B2" not in dumped


def test_ai_may_only_rearrange_words_already_in_the_line(app_with_temp_db, tournament, monkeypatch):
    module = _enable_ai(monkeypatch)

    def fake_post(url, json=None, timeout=None, headers=None):
        return FakeResponse(_gemini_body([
            {"line_number": 1, "first_name": "Nowak", "last_name": ""},
            {"line_number": 2, "first_name": "Ewa", "last_name": "Nowak"},
            {"line_number": 3, "first_name": "Mira", "last_name": "Ostrowska"},
            {"line_number": 4, "first_name": "Nowak", "last_name": "Nowak"},
        ]))

    monkeypatch.setattr(module.requests, "post", fake_post)
    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={
            "text": "Nowak B1K\nNowak B2 K\nOSTROWSKA Mira (Klub Test) B3K\nNowak B1 M",
            "use_ai": True,
        },
    )
    assert response.status_code == 200
    players = {player["line_number"]: player for player in response.get_json()["players"]}
    assert players[1]["first_name"] == ""
    assert players[1]["last_name"] == "Nowak"
    assert players[2]["first_name"] == ""
    assert players[2]["last_name"] == "Nowak"
    assert players[3]["first_name"] == "Mira"
    assert players[3]["last_name"] == "Ostrowska"
    assert players[4]["first_name"] == ""
    assert players[4]["last_name"] == "Nowak"
    assert response.get_json()["ai_changed_count"] == 1


def test_null_players_from_gemini_is_a_failure_not_a_500(app_with_temp_db, tournament, monkeypatch):
    module = _enable_ai(monkeypatch)
    monkeypatch.setattr(
        module.requests,
        "post",
        lambda *a, **k: FakeResponse({"candidates": [{"content": {"parts": [{"text": json.dumps({"players": None})}]}}]}),
    )
    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament}/players/parse-import",
        json={"text": "Nowak B1K", "use_ai": True},
    )
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["players"][0]["last_name"] == "Nowak"
    assert "Podgląd lokalny" in payload["ai_error"]


def test_ai_failure_log_keeps_error_type_and_status(app_with_temp_db, tournament, monkeypatch, caplog):
    module = _enable_ai(monkeypatch)

    class Boom(Exception):
        def __init__(self):
            self.response = type("Resp", (), {"status_code": 503})()

    monkeypatch.setattr(module.requests, "post", lambda *a, **k: (_ for _ in ()).throw(Boom()))
    with caplog.at_level("INFO"):
        app_with_temp_db.test_client().post(
            f"/admin/api/tournaments/{tournament}/players/parse-import",
            json={"text": "Nowak B1K", "use_ai": True},
        )
    events = [record.getMessage() for record in caplog.records if "import_players_ai" in record.getMessage()]
    assert events
    joined = " ".join(events)
    assert "Boom" in joined
    assert "503" in joined
    assert "Nowak" not in joined


def test_organizer_parse_import_matches_the_admin_rules(full_app_with_temp_db, monkeypatch):
    module = _enable_ai(monkeypatch)
    calls = []
    monkeypatch.setattr(module.requests, "post", lambda *a, **k: calls.append(True) or FakeResponse(_gemini_body([])))

    client = full_app_with_temp_db.test_client()
    series_id = client.post("/admin/api/series", json={"name": "Tour AI", "slug": "tour-ai"}).get_json()["id"]
    invited = client.post(
        f"/admin/api/series/{series_id}/members",
        json={"email": "organizer@example.org", "role": "owner"},
    ).get_json()
    token = re.search(r"token=([^&]+)", invited["invite_url"]).group(1)
    session = client.post(f"/organizer/api/invite/{token}", json={"password": PASSWORD}).get_json()["token"]
    headers = {"Authorization": f"Bearer {session}"}
    created = client.post(
        f"/organizer/api/series/{series_id}/tournaments",
        json={"name": "Puchar AI", "start_date": "2027-07-16", "end_date": "2027-07-18",
              "city": "Düren", "country": "de", "court_count": 2, "tier": "CH50"},
        headers=headers,
    )
    assert created.status_code == 201, created.get_json()
    tid = created.get_json()["id"]

    preview = client.post(
        f"/organizer/api/tournaments/{tid}/players/parse-import",
        json={"text": "Nowak B1K"},
        headers=headers,
    )
    assert preview.status_code == 200
    assert calls == []
    assert preview.get_json()["ai_offered"] is True

    bad = client.post(
        f"/organizer/api/tournaments/{tid}/players/parse-import",
        json={"text": "Nowak B1K", "use_ai": "yes"},
        headers=headers,
    )
    assert bad.status_code == 400

    asked = client.post(
        f"/organizer/api/tournaments/{tid}/players/parse-import",
        json={"text": "Nowak B1K", "use_ai": True},
        headers=headers,
    )
    assert asked.status_code == 200
    assert calls == [True]


def test_restricted_country_stays_empty_after_ai_preview_and_import(full_app_with_temp_db, monkeypatch):
    from wyniki import database
    from wyniki.db_models import GlobalPlayer, db

    module = _enable_ai(monkeypatch)
    monkeypatch.setattr(
        module.requests,
        "post",
        lambda *a, **k: FakeResponse(_gemini_body([{
            "line_number": 1, "first_name": "Iga", "last_name": "Testowa", "country": "QZ",
        }])),
    )
    client = full_app_with_temp_db.test_client()
    tid = database.insert_tournament("Puchar Restrict", "2026-05-01", "2026-05-02", active=True)
    database.insert_player(tid, "Iga Testowa", "B2", "QZ", first_name="Iga", last_name="Testowa", gender="K")
    entry = database.fetch_players(tid)[0]
    gp_id = entry["global_player_id"]
    with full_app_with_temp_db.app_context():
        gp = db.session.get(GlobalPlayer, gp_id)
        gp.country = "QZ"
        db.session.commit()
    flagged = client.put(f"/admin/api/global-players/{gp_id}/restrictions", json={"country": True})
    assert flagged.status_code == 200

    other = database.insert_tournament("Puchar Import", "2026-06-01", "2026-06-02", active=True)
    parsed = client.post(
        f"/admin/api/tournaments/{other}/players/parse-import",
        json={"text": "Iga Testowa B2 QZ", "use_ai": True},
    )
    assert parsed.status_code == 200
    client.post(f"/admin/api/tournaments/{other}/players/bulk", json={"players": parsed.get_json()["players"]})
    imported = database.fetch_players(other)
    assert imported
    assert not (imported[0].get("country") or "").strip()


@pytest.mark.parametrize("line", [
    "Mira Ostrowska kat. B2 K",
    "12 Mira Ostrowska B2 K",
    "Mira Ostrowska B2 K 12.03.1988 tel 600-700-800 mail: mira@example.com",
])
def test_labels_and_bare_ordinals_do_not_end_up_in_the_name(line):
    from wyniki.api.player_import import _parse_import_players_text

    players, skipped = _parse_import_players_text(line)
    assert [(p["first_name"], p["last_name"], p["category"], p["gender"]) for p in players] == [
        ("Mira", "Ostrowska", "B2", "K"),
    ]
    assert skipped == []


def test_ai_may_split_words_joined_by_a_slash_but_not_add_any():
    from wyniki.api.player_import_clean import name_words_occur_in_line

    assert name_words_occur_in_line("Mira", "Ostrowska", "Ostrowska/Mira")
    assert not name_words_occur_in_line("Ewa", "Ostrowska", "Ostrowska/Mira")


@pytest.mark.parametrize(("line", "first_name", "last_name", "gender", "country"), [
    ("Mira Li B2 K PL", "Mira", "Li", "K", "PL"),
    ("Mira Li B2 K", "Mira", "Li", "K", ""),
    ("Piotr de Lis B2 M DE", "Piotr de", "Lis", "M", "DE"),
    ("Mira Kobusz B2 K PL", "Mira", "Kobusz", "K", "PL"),
    ("Mira Ostrowska kob. B2 lt", "Mira", "Ostrowska", "K", "LT"),
])
def test_short_name_parts_are_not_taken_for_country_or_gender(line, first_name, last_name, gender, country):
    from wyniki.api.player_import import _parse_import_players_text

    players, _ = _parse_import_players_text(line)
    row = players[0]
    assert (row["first_name"], row["last_name"], row["gender"], row["country"]) == (
        first_name, last_name, gender, country,
    )
