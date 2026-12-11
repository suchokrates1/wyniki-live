"""Column helpers shared by the ORM tables that mirror the migrations."""
from __future__ import annotations

from sqlalchemy import text as sql_text

from .db_models import db, utc_now_iso

AI = {"sqlite_autoincrement": True}
NOW = sql_text("CURRENT_TIMESTAMP")


def id_column():
    return db.Column(db.Integer, primary_key=True, nullable=True)


def text_column(*, required: bool = False, default: str | None = None, expression: str | None = None, unique: bool = False):
    kwargs: dict = {"nullable": not required}
    if default is not None:
        kwargs["default"] = default
    if expression is not None:
        kwargs["server_default"] = sql_text(expression)
    if unique:
        kwargs["unique"] = True
    return db.Column(db.Text, **kwargs)


def int_column(*, required: bool = False, default: int | None = None, expression: str | None = None):
    kwargs: dict = {"nullable": not required}
    if default is not None:
        kwargs["default"] = default
    if expression is not None:
        kwargs["server_default"] = sql_text(expression)
    return db.Column(db.Integer, **kwargs)


def fk_column(table: str, *, required: bool = False, ondelete: str = "CASCADE"):
    return db.Column(db.Integer, db.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=not required)


def pk_column(table: str, *, ondelete: str = "CASCADE"):
    """One column of a composite primary key. Those are NOT NULL in the migrations."""
    return db.Column(db.Integer, db.ForeignKey(f"{table}.id", ondelete=ondelete), primary_key=True)


def entrant_column():
    return db.Column(db.Integer, db.ForeignKey("entrants.id", ondelete="SET NULL"))


def stamp_column():
    return db.Column(db.Text, default=utc_now_iso, server_default=NOW)
