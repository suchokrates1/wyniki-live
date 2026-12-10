"""The overlay names the category from its id, not from a cut of the group label."""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    db_path = tmp_path / "overlay-category.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database

    database.init_db()
    connection = sqlite3.connect(str(db_path))
    connection.execute(
        "INSERT INTO tournaments (id, name, start_date, end_date) VALUES (50, 'Cup', '2026-01-01', '2026-01-02')"
    )
    yield connection
    connection.close()


def test_the_overlay_uses_the_category_name_even_when_the_group_label_differs(conn):
    category_id = conn.execute(
        "INSERT INTO tournament_categories (tournament_id, label) VALUES (50, 'B1 Mężczyźni')"
    ).lastrowid
    group_id = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name, tournament_category_id) VALUES (50, 'B1 Men — Grupa A', ?)",
        (category_id,),
    ).lastrowid
    conn.commit()
    from wyniki.services.umpire_overlay_meta import _resolve_live_overlay_category

    from_plan = _resolve_live_overlay_category(
        50,
        {"category_id": category_id, "category_name": "B1 Men — Grupa A — Finał"},
        None,
        None,
        None,
    )
    from_group = _resolve_live_overlay_category(
        50,
        None,
        {"group_id": group_id},
        None,
        None,
    )
    assert from_plan == "B1 Mężczyźni"
    assert from_group == "B1 Mężczyźni"


def test_a_group_without_a_category_still_gives_the_overlay_its_prefix(conn):
    group_id = conn.execute(
        "INSERT INTO bracket_groups (tournament_id, name) VALUES (50, 'B1 Men — Grupa A')"
    ).lastrowid
    conn.commit()
    from wyniki.services.umpire_overlay_meta import _resolve_live_overlay_category

    assert _resolve_live_overlay_category(50, None, {"group_id": group_id}, None, None) == "B1 Men"
