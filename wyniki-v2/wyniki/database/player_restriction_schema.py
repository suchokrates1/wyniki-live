"""The flags that restrict one global player's stored data.

A small table, not extra columns on global_players: the flags are the source of truth,
and a missing row means nothing is restricted. The player's name, results, gender,
category and name recording stay on the person; these flags only say which optional
fields must stay empty.
"""
from __future__ import annotations

import sqlite3


def create_player_data_restrictions(cursor: sqlite3.Cursor) -> str:
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS player_data_restrictions (
            global_player_id INTEGER PRIMARY KEY REFERENCES global_players(id) ON DELETE CASCADE,
            birth_date INTEGER NOT NULL DEFAULT 0,
            photo INTEGER NOT NULL DEFAULT 0,
            country INTEGER NOT NULL DEFAULT 0,
            profile_hidden INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    return "created"
