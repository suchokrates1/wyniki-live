"""A staged simulation writes its results onto the match.

The insert used to copy each result into match_history. That table is gone
after the migrations, so this fails while the script still targets it.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


def _stages():
    path = Path(__file__).parent / "scripts" / "simulate_mp_stages.py"
    spec = importlib.util.spec_from_file_location("simulate_mp_stages", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_a_simulated_result_is_stamped_on_the_match(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "sim.sqlite3"))
    from wyniki.config import settings

    settings.database_path = str(tmp_path / "sim.sqlite3")
    from wyniki import database

    database.init_db()
    tournament_id = database.insert_tournament("Sim Cup", "2026-06-01", "2026-06-02", active=True)
    _stages()._insert_results(tournament_id, [{
        "player1": "Ada Kol",
        "player2": "Ewa Lis",
        "phase": "Grupowa",
        "category": "B1",
        "sets_history": [
            {"set_number": 1, "player1_games": 4, "player2_games": 1},
            {"set_number": 2, "player1_games": 4, "player2_games": 2},
        ],
        "player1_sets": 2,
        "player2_sets": 0,
        "score_a": [4, 4],
        "score_b": [1, 2],
        "duration_seconds": 1800,
        "ended_ts": "2026-06-01T10:00:00Z",
    }])

    with database.db_conn() as conn:
        row = conn.execute(
            """
            SELECT status, finished_at, duration_seconds, category, stats_mode, sets_history
            FROM matches WHERE tournament_id = ?
            """,
            (tournament_id,),
        ).fetchone()
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'match_history'"
        ).fetchone() is None
    assert row["status"] == "finished"
    assert row["finished_at"] == "2026-06-01T10:00:00Z"
    assert row["duration_seconds"] == 1800
    assert row["category"] == "B1"
    assert row["stats_mode"] == "basic"
    assert "player1_games" in row["sets_history"]
