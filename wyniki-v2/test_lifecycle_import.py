import json
from lifecycle_helpers import app_with_temp_db  # noqa: F401


def test_player_import_preview_groups_players_by_start_category(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Preview Cup", "2026-04-26", "2026-04-27", active=True)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={
            "text": "Jan Kowalski B1M PL\nAnna Nowak B1 K\nMaria Test kobiety B2 DE\nPiotr Example B3 men"
        },
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 4
    assert {player["gender"] for player in payload["players"]} == {"K", "M"}
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B1K": 1,
        "B1M": 1,
        "B2K": 1,
        "B3M": 1,
    }


def test_bulk_import_players_normalizes_gender_category_and_country(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Bulk Cup", "2026-04-26", "2026-04-27", active=True)
    client = app_with_temp_db.test_client()

    response = client.post(
        f"/admin/api/tournaments/{tournament_id}/players/bulk",
        json={
            "players": [
                {
                    "first_name": "Anna",
                    "last_name": "Nowak",
                    "category": "b1",
                    "gender": "kobiety",
                    "country": "pl",
                },
                {
                    "first_name": "Piotr",
                    "last_name": "Kowalski",
                    "category": "B2",
                    "gender": "men",
                    "country": "de",
                },
            ]
        },
    )

    assert response.status_code == 200
    players = database.fetch_players(tournament_id)
    assert [(player["last_name"], player["category"], player["gender"], player["country"]) for player in players] == [
        ("Kowalski", "B2", "M", "DE"),
        ("Nowak", "B1", "K", "PL"),
    ]


def test_player_import_preview_supports_sectioned_start_list(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import Sections Cup", "2026-05-22", "2026-05-24", active=True)

    text = """Ýzien dobry
Podaję listę startową Mistrzostw Polski w Blind Tenisie 22-24.05.2026
22.05 po klasyfikacji ok. 19:00 odbędzie się losowanie w kategoriach, gdzie jest zapisanych więcej niż 5 zawodników.
Ostateczny termin odwołań mija 15.05.2026 bez konsekwencji zwrotu kosztów.

B1 Kobiet
Justyna\tSzafranek
Magdalena Kokot-Rybińska
Monika\tDubiel

B1 Mężczyzn
ŝukasz  Chmielewski
Rafał Sudoł
Sławomir\tTolak – Ciszewski

B2 Kobiet
Małgorzata Ignasiak
Katarzyna Pietruszyńska
Justyna Stopierzyńska

B2 Mężczyzn
Mateusz\tCiborowski
Marian\tWywiórski
Michał\tOrchowski
Mariusz\tKowalski
ŝukasz\tKonklewski
Emil\tStopierzynski
Tomasz\tGawrych
Jarosław\tStopierzyński

B3 Kobiet
Kamilla  Malak
Aleksandra  Karakula
Małgorzata  Olkiewicz

B3 Mężczyzna
Damian\tHortecki
Michal\tStypa
Jakub\tMaciejewski
Piotr\tKopyciński
Tomasz\tBłoński
Marcin\tBłoński

B4 Kobiet
Oliwia\tMarciniak
Kinga\tPrzewoźna
Katarzyna\tAntczak

B4 Mężczyzna
Mateusz\tBalwierz
Zbigniew Haftka
Jarosław\tSkarżyński
Kamil\tSzulc
Miłosz\tOpoka
Michał\tStanisławski"""

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": text},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 35
    assert payload["needs_attention_count"] == 0
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B1K": 3,
        "B1M": 3,
        "B2K": 3,
        "B2M": 8,
        "B3K": 3,
        "B3M": 6,
        "B4K": 3,
        "B4M": 6,
    }


def test_player_import_preview_groups_b34_as_mixed_only_for_configured_tournament(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import B34 Mixed Cup", "2026-06-10", "2026-06-12", active=True)
    database.confirm_tournament_categories(
        tournament_id,
        [{"label": "B3/4 Mixed", "hint_bands": ["B3", "B4"]}],
    )

    text = """B3/4 Mixed
Anna Kowalska
Piotr Nowak

Jan Kowalski B34M PL
Maria Test B34 K DE"""

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": text},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 4
    assert len(payload["tournament_categories"]) == 1
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {"B34": 4}


def test_player_import_preview_splits_b34_by_gender_without_mixed_config(app_with_temp_db):
    from wyniki import database

    tournament_id = database.insert_tournament("Import B34 Split Cup", "2026-06-10", "2026-06-12", active=True)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": "Jan Kowalski B34M PL\nMaria Test B34 K DE"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert {item["start_group"]: item["count"] for item in payload["summary"]} == {
        "B34K": 1,
        "B34M": 1,
    }


def test_player_import_preview_uses_ai_to_fill_missing_country(app_with_temp_db, monkeypatch):
    from wyniki import database
    from wyniki.api import admin_tournaments

    tournament_id = database.insert_tournament("Import AI Cup", "2026-05-22", "2026-05-24", active=True)

    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_api_key', 'test-key')
    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_model', 'gemini-2.5-flash')
    monkeypatch.setattr(admin_tournaments.settings, 'import_players_ai_timeout_seconds', 5)

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "players": [
                                                {
                                                    "line_number": 1,
                                                    "first_name": "Jan",
                                                    "last_name": "Kowalski",
                                                    "category": "B1",
                                                    "gender": "M",
                                                    "country": "PL",
                                                    "notes": "Likely Polish player",
                                                },
                                                {
                                                    "line_number": 2,
                                                    "first_name": "Anna",
                                                    "last_name": "Nowak",
                                                    "category": "B1",
                                                    "gender": "K",
                                                    "country": "PL",
                                                    "notes": "Likely Polish player",
                                                },
                                            ]
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    def fake_post(url, json=None, timeout=None, headers=None):
        assert 'gemini-2.5-flash:generateContent' in url
        # the key goes in a header; in the address it would reach the logs with every error
        assert 'test-key' not in url
        assert headers == {'x-goog-api-key': 'test-key'}
        assert json['generationConfig']['responseMimeType'] == 'application/json'
        assert timeout == 5
        return FakeResponse()

    from wyniki.api import player_import

    monkeypatch.setattr(player_import.requests, 'post', fake_post)

    response = app_with_temp_db.test_client().post(
        f"/admin/api/tournaments/{tournament_id}/players/parse-import",
        json={"text": "Jan Kowalski B1M\nAnna Nowak B1K"},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert payload['count'] == 2
    assert [player['country'] for player in payload['players']] == ['PL', 'PL']
    assert all(player['ai_assisted'] is True for player in payload['players'])
    assert all(player['warnings'] == [] for player in payload['players'])
