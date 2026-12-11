"""Join a caller's connection, or open one.

A database function that can run inside a larger transaction takes an optional
connection. ``join_conn`` uses that connection and does not commit it. With no
connection passed, the function opens its own and commits the way it does today.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager

from .connection import db_conn


@contextmanager
def join_conn(conn: sqlite3.Connection | None) -> Generator[sqlite3.Connection]:
    """Use ``conn`` when the caller owns the transaction; otherwise open one.

    This does not commit. A function that opened the connection commits it
    itself, as it did before a caller could pass one in.
    """
    if conn is not None:
        yield conn
        return
    with db_conn() as owned:
        yield owned
