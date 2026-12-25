"""Invented ranking-engine fixtures. Numbers and names are made up for the tests."""
from __future__ import annotations

from copy import deepcopy
from datetime import date

from wyniki.services.ranking_engine import Finish, PlayerResult, parse_rules


def rules_dict(**overrides):
    data = {
        "format_version": 1,
        "window": {"type": "rolling", "weeks": 52},
        "tiers": {
            "BIG": {
                "label": "Big events",
                "points": {"round": {"W": 90, "F": 70, "SF": 40, "QF": 20, "R16": 10}},
                "best": None,
            },
            "SMALL": {
                "label": "Small events",
                "points": {"round": {"W": 40, "F": 20, "SF": 10, "QF": 4}},
                "best": None,
            },
        },
        "sources": ["round"],
        "best_total": None,
        "require_confirmed_class": False,
        "outside_class": "own_category",
        "unscored_finishers": "keep_places",
        "class_change": "separate",
        "tie_break": [],
    }
    data.update(overrides)
    return data


def parsed(**overrides):
    return parse_rules(rules_dict(**overrides))


def finish(place=None, round=None, group_place=None):
    return Finish(place=place, round=round, group_place=group_place)


def result(
    player_id,
    *,
    key,
    name,
    when,
    tier="BIG",
    draw="B1",
    classes=("B1",),
    player_class="B1",
    gender="K",
    confirmed=True,
    place=None,
    round=None,
    group_place=None,
    tournament_id=1,
    country="",
    host="",
    size=None,
    record=None,
):
    return PlayerResult(
        global_player_id=player_id,
        tournament_key=key,
        tournament_id=tournament_id,
        name=name,
        date=when if isinstance(when, date) else date.fromisoformat(when),
        tier=tier,
        draw=draw,
        draw_classes=tuple(classes),
        player_class=player_class,
        gender=gender,
        class_confirmed=confirmed,
        finish=finish(place, round, group_place),
        country=country,
        host_country=host,
        draw_size=size,
        record=record,
    )


def category(payload, code="B1K"):
    return next(item for item in payload["categories"] if item["code"] == code)


def row_of(payload, player_id, code="B1K"):
    return next(item for item in category(payload, code)["rows"] if item["global_player_id"] == player_id)


def frozen_copy(value):
    return deepcopy(value)
