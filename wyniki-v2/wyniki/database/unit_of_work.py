"""The only ORM write door.

Request handlers change rows, then call these functions. They do not call
db.session.add or db.session.commit, and they do not paste SQL. Raw SQL stays
in the other modules. ``write_conn`` lends them this session's connection so a
match row and the SQL that follows it commit or roll back together, instead of
opening a second connection beside the session.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from typing import cast

from ..db_models import db


def add_row(instance):
    db.session.add(instance)
    return instance


def delete_row(instance) -> None:
    db.session.delete(instance)


def flush_writes() -> None:
    db.session.flush()


def commit_writes() -> None:
    db.session.commit()


def rollback_writes() -> None:
    db.session.rollback()


def reload_row(instance) -> None:
    """Read a row again after another connection committed it.

    The request transaction started before that write, so a refresh on it still
    sees the old values. End the transaction, then read.
    """
    db.session.expire(instance)
    db.session.commit()
    db.session.refresh(instance)


@contextmanager
def write_conn() -> Generator[sqlite3.Connection]:
    """The session's connection. Commit on the way out; roll back on any exception."""
    raw = cast(sqlite3.Connection, db.session.connection().connection.dbapi_connection)
    previous = raw.row_factory
    raw.row_factory = sqlite3.Row
    try:
        yield raw
        db.session.commit()
    except BaseException:
        db.session.rollback()
        raise
    finally:
        raw.row_factory = previous
