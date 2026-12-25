"""Tables the migration runner creates beyond the models in db_models.py.

Migrations are the schema. These classes exist so create_all describes the same
tables, defaults, nullability, keys and indexes. The entrant triggers are SQL
and stay in database/entrant_triggers.py; create_all installs that same SQL.
"""
from __future__ import annotations

from sqlalchemy import event
from sqlalchemy import text as sql_text

from .db_models import db
from .orm_support import AI, NOW, entrant_column, fk_column, id_column, int_column, pk_column, stamp_column, text_column

class AppSetting(db.Model):
    __tablename__ = "app_settings"
    key = db.Column(db.Text, primary_key=True, nullable=True)
    value = db.Column(db.Text)


class SchemaMigration(db.Model):
    __tablename__ = "schema_migrations"
    name = db.Column(db.Text, primary_key=True, nullable=True)
    applied_at = db.Column(db.Text, nullable=False, server_default=NOW)
    detail = db.Column(db.Text)
    number = db.Column(db.Integer)


class Account(db.Model):
    __tablename__ = "accounts"
    __table_args__ = AI
    id = id_column()
    email = db.Column(db.Text(collation="NOCASE"), nullable=False, unique=True)
    name = text_column(required=True, default="", expression="''")
    password_hash = text_column(required=True, default="", expression="''")
    disabled = int_column(required=True, default=0, expression="0")
    last_login_at = db.Column(db.Text)
    created_at = stamp_column()
    language = text_column(required=True, default="en", expression="'en'")
    is_admin = int_column(required=True, default=0, expression="0")


class AuditLog(db.Model):
    __tablename__ = "audit_log"
    __table_args__ = (db.Index("idx_audit_log_tournament", "tournament_id", "id"), AI)
    id = id_column()
    account_id = db.Column(db.Integer)
    account_email = text_column(required=True, default="", expression="''")
    tournament_id = db.Column(db.Integer)
    action = text_column(required=True)
    detail = text_column(required=True, default="{}", expression="'{}'")
    created_at = text_column(required=True)


class Series(db.Model):
    __tablename__ = "series"
    __table_args__ = (
        db.Index("idx_series_host", "host", unique=True, sqlite_where=sql_text("host <> ''")),
        AI,
    )
    id = id_column()
    name = text_column(required=True)
    slug = text_column(required=True, unique=True)
    country = text_column(required=True, default="", expression="''")
    website = text_column(required=True, default="", expression="''")
    valid_until = text_column(required=True, default="", expression="''")
    created_at = stamp_column()
    logo_path = text_column(required=True, default="", expression="''")
    logo_dark_path = text_column(required=True, default="", expression="''")
    max_tournaments_per_year = int_column(required=True, default=0, expression="0")
    max_courts = int_column(required=True, default=0, expression="0")
    host = text_column(required=True, default="", expression="''")
    short_name = text_column(required=True, default="", expression="''")
    tagline = text_column(required=True, default="", expression="''")
    color_light = text_column(required=True, default="", expression="''")
    color_dark = text_column(required=True, default="", expression="''")
    color_header = text_column(required=True, default="", expression="''")
    icon_path = text_column(required=True, default="", expression="''")


class SeriesMember(db.Model):
    __tablename__ = "series_members"
    series_id = pk_column("series")
    account_id = pk_column("accounts")
    role = text_column(required=True, default="editor", expression="'editor'")
    created_at = stamp_column()


class SeriesNotice(db.Model):
    __tablename__ = "series_notices"
    series_id = pk_column("series")
    kind = db.Column(db.Text, primary_key=True)
    valid_until = db.Column(db.Text, primary_key=True)
    sent_at = text_column(required=True)


class SeriesTournament(db.Model):
    __tablename__ = "series_tournaments"
    __table_args__ = (db.Index("idx_series_tournaments_tournament", "tournament_id"),)
    series_id = pk_column("series")
    tournament_id = pk_column("tournaments")
    tier = text_column(required=True, default="", expression="''")
    counts_for_ranking = int_column(required=True, default=1, expression="1")


class PublishedRanking(db.Model):
    __tablename__ = "published_rankings"
    __table_args__ = (db.Index("idx_published_rankings_series", "series_id", "id"), AI)
    id = id_column()
    series_id = fk_column("series", required=True)
    as_of = text_column(required=True)
    published_at = text_column(required=True)
    is_sample = int_column(required=True, default=0, expression="0")
    payload = text_column(required=True)


class RankingRules(db.Model):
    __tablename__ = "ranking_rules"
    __table_args__ = (db.Index("idx_ranking_rules_series", "series_id", "id"), AI)
    id = id_column()
    series_id = fk_column("series", required=True)
    saved_at = text_column(required=True)
    rules = text_column(required=True)


class MemberTournament(db.Model):
    __tablename__ = "member_tournaments"
    series_id = pk_column("series")
    account_id = pk_column("accounts")
    tournament_id = pk_column("tournaments")


class TournamentCategory(db.Model):
    __tablename__ = "tournament_categories"
    __table_args__ = (
        db.UniqueConstraint("tournament_id", "label"),
        db.Index("idx_tournament_categories_tid", "tournament_id", "sort_order"),
        AI,
    )
    id = id_column()
    tournament_id = fk_column("tournaments", required=True)
    label = text_column(required=True)
    preset_key = text_column(default="", expression="''")
    sort_order = int_column(default=0, expression="0")
    is_active = int_column(default=1, expression="1")
    hint_bands = text_column(default="[]", expression="'[]'")
    is_doubles = int_column(required=True, default=0, expression="0")
    created_at = stamp_column()


class BracketGroup(db.Model):
    __tablename__ = "bracket_groups"
    __table_args__ = AI
    id = id_column()
    tournament_id = fk_column("tournaments", required=True)
    name = text_column(required=True)
    order_num = int_column(default=0, expression="0")
    play_format = text_column(required=True, default="groups_knockout", expression="'groups_knockout'")
    tournament_category_id = db.Column(db.Integer)


class BracketGroupPlayer(db.Model):
    __tablename__ = "bracket_group_players"
    __table_args__ = AI
    id = id_column()
    group_id = fk_column("bracket_groups", required=True)
    player_id = db.Column(db.Integer)
    player_name = text_column(required=True)
    team_id = db.Column(db.Integer)
    entrant_id = entrant_column()


class BracketKnockout(db.Model):
    __tablename__ = "bracket_knockout"
    __table_args__ = AI
    id = id_column()
    tournament_id = fk_column("tournaments", required=True)
    phase = text_column(required=True)
    position = int_column(default=1, expression="1")
    player1_name = db.Column(db.Text)
    player2_name = db.Column(db.Text)
    winner_name = db.Column(db.Text)
    score_summary = db.Column(db.Text)
    finish_reason = text_column(default="normal", expression="'normal'")
    result_note = db.Column(db.Text)
    winner_to = db.Column(db.Text)
    loser_to = db.Column(db.Text)
    entrant1_id = entrant_column()
    entrant2_id = entrant_column()
    winner_entrant_id = entrant_column()
    stage = db.Column(db.Text)
    draw = db.Column(db.Text)
    round = db.Column(db.Text)
    category_id = fk_column("tournament_categories", ondelete="SET NULL")
    phase_coded = db.Column(db.Text)


from . import orm_records  # noqa: E402,F401


def _install_entrant_triggers(_target, connection, **_kwargs) -> None:
    from .database.entrant_triggers import create_entrant_triggers

    create_entrant_triggers(connection.connection.cursor())


event.listen(db.metadata, "after_create", _install_entrant_triggers)
