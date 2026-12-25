"""The ranking screen's API: rules in the database, a preview that stores nothing, publishing."""
from __future__ import annotations

import pytest

from test_ranking_engine_helpers import rules_dict
from test_ranking_results import series  # noqa: F401  (a fixture)

DAY = {"as_of": "2026-12-01"}


@pytest.fixture()
def panel(series):  # noqa: F811
    from app import create_app

    application = create_app()
    application.config["TESTING"] = True
    return application.test_client(), f"/admin/api/series/{series[0]}/ranking", series[1]


def _with_rules(panel):
    client, url, _ids = panel
    assert client.put(f"{url}/rules", json={"rules": rules_dict()}).status_code == 200
    return client, url


def test_rules_are_saved_as_given_and_bad_ones_say_where(panel):
    client, url, _ids = panel
    first = client.get(url).get_json()
    assert first["rules"] is None and first["publications"] == [] and len(first["tournaments"]) == 3
    bad = rules_dict(best_total=0, outside_class="maybe")
    refused = client.put(f"{url}/rules", json={"rules": bad})
    assert refused.status_code == 400
    assert {item["path"] for item in refused.get_json()["problems"]} == {"best_total", "outside_class"}
    assert client.put(f"{url}/rules", json={}).status_code == 400
    assert client.get(url).get_json()["rules"] is None
    _with_rules(panel)
    stored = client.get(url).get_json()
    assert stored["rules"] == rules_dict() and stored["rules_saved_at"]


def test_a_preview_needs_rules_and_a_date_and_stores_nothing(panel):
    client, url, ids = panel
    assert client.post(f"{url}/preview", json=DAY).status_code == 409
    _with_rules(panel)
    assert client.post(f"{url}/preview", json={"as_of": "soon"}).status_code == 400
    answer = client.post(f"{url}/preview", json=DAY).get_json()
    rows = answer["categories"][0]["rows"]
    assert [(row["name"], row["place"], row["points"]) for row in rows] == [("Ada North", 1, 90), ("Bea North", 2, 70)]
    assert answer["result_count"] == 2 and answer["problems"] == [] and ids
    assert client.get(url).get_json()["publications"] == []


def test_a_problem_names_the_tournament(panel):
    client, url, _ids = panel
    _with_rules(panel)
    row = next(item for item in client.get(url).get_json()["tournaments"] if item["name"] == "Hill Open")
    client.put(f"{url.removesuffix('/ranking')}/tournaments/{row['id']}", json={"tier": "HUGE"})
    problems = client.post(f"{url}/preview", json=DAY).get_json()["problems"]
    assert problems == [{"code": "unknown_tier", "player": "", "tournament": "Hill Open", "draw": "", "value": "HUGE"}]
    assert client.post(f"{url}/publish", json={**DAY, "fingerprint": client.post(f"{url}/preview", json=DAY).get_json()["fingerprint"]}).status_code == 400


def test_only_the_previewed_ranking_is_published(panel):
    client, url = _with_rules(panel)
    seen = client.post(f"{url}/preview", json=DAY).get_json()["fingerprint"]
    assert client.post(f"{url}/publish", json=DAY).status_code == 409
    changed = rules_dict()
    changed["tiers"]["BIG"]["points"]["round"]["W"] = 95
    client.put(f"{url}/rules", json={"rules": changed})
    assert client.post(f"{url}/publish", json={**DAY, "fingerprint": seen}).status_code == 409
    assert client.get(url).get_json()["publications"] == []
    seen = client.post(f"{url}/preview", json=DAY).get_json()["fingerprint"]
    published = client.post(f"{url}/publish", json={**DAY, "fingerprint": seen})
    assert published.status_code == 201
    only = published.get_json()["publications"]
    assert [(item["as_of"], item["is_sample"]) for item in only] == [("2026-12-01", False)]


def _publish(client, url, day, **more):
    body = {"as_of": day, **more}
    seen = client.post(f"{url}/preview", json=body).get_json()
    assert client.post(f"{url}/publish", json={**body, "fingerprint": seen["fingerprint"]}).status_code == 201
    return [row["previous_place"] for row in seen["categories"][0]["rows"]]


def test_movement_counts_from_the_last_real_ranking_of_an_earlier_day(panel):
    client, url = _with_rules(panel)
    assert _publish(client, url, "2026-10-01", is_sample=True) == [None, None]
    assert _publish(client, url, "2026-11-01") == [None, None]  # a sample is no ranking
    assert _publish(client, url, "2026-11-01") == [None, None]  # a correction of the same day
    assert _publish(client, url, "2026-12-01") == [1, 2]


def test_withdrawing_shows_the_ranking_before_it(panel):
    from wyniki.database.published_rankings import newest_published_ranking

    client, url = _with_rules(panel)
    series_id = int(url.split("/")[4])
    _publish(client, url, "2026-11-01")
    _publish(client, url, "2026-12-01")
    newest = client.get(url).get_json()["publications"][0]["id"]
    other = url.replace(f"/{series_id}/", f"/{series_id + 1}/")
    assert client.delete(f"{other}/publications/{newest}").status_code == 404
    assert client.delete(f"{url}/publications/{newest}").status_code == 200
    assert newest_published_ranking(series_id)["as_of"] == "2026-11-01"


def test_a_new_tier_leaves_the_counting_as_it_was(panel):
    client, url, _ids = panel
    row = next(item for item in client.get(url).get_json()["tournaments"] if item["name"] == "Friendly")
    assert row["counts_for_ranking"] == 0
    address = f"{url.removesuffix('/ranking')}/tournaments/{row['id']}"
    client.put(address, json={"tier": "SMALL"})
    client.put(address, json={"counts_for_ranking": True})
    after = next(item for item in client.get(url).get_json()["tournaments"] if item["name"] == "Friendly")
    assert (after["tier"], after["counts_for_ranking"]) == ("SMALL", 1)


def test_the_screen_is_for_administrators_only(series):  # noqa: F811
    from app import create_app

    application = create_app()
    application.config["TESTING"] = False
    client = application.test_client()
    url = f"/admin/api/series/{series[0]}/ranking"
    answers = [client.get(url), client.put(f"{url}/rules", json={}), client.post(f"{url}/preview", json=DAY),
               client.post(f"{url}/publish", json=DAY), client.delete(f"{url}/publications/1")]
    assert all(answer.status_code in (401, 403, 503) for answer in answers), [a.status_code for a in answers]
