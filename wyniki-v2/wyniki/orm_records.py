"""Series records, entrants, push and the umpire panic tables.

See orm_tables.py: these models describe the migration schema.
"""
from __future__ import annotations

from sqlalchemy import text as sql_text

from .db_models import db, utc_now_iso
from .orm_support import AI, NOW, fk_column, id_column, int_column, pk_column, stamp_column, text_column

class TournamentTeam(db.Model):
    __tablename__ = "tournament_teams"
    __table_args__ = (
        db.UniqueConstraint("category_id", "pair_key"),
        db.Index("idx_tournament_teams_tid", "tournament_id", "category_id"),
        AI,
    )
    id = id_column()
    tournament_id = fk_column("tournaments", required=True)
    category_id = fk_column("tournament_categories", required=True)
    player1_id = fk_column("players", required=True)
    player2_id = fk_column("players", required=True)
    display_name = text_column(required=True)
    pair_key = text_column(required=True)
    created_at = stamp_column()


class Entrant(db.Model):
    __tablename__ = "entrants"
    __table_args__ = (
        db.CheckConstraint("(player_id IS NULL) <> (team_id IS NULL)"),
        db.Index("idx_entrants_tournament", "tournament_id"),
        db.Index("idx_entrants_player", "player_id", unique=True, sqlite_where=sql_text("player_id IS NOT NULL")),
        db.Index("idx_entrants_team", "team_id", unique=True, sqlite_where=sql_text("team_id IS NOT NULL")),
        AI,
    )
    id = id_column()
    tournament_id = fk_column("tournaments", required=True)
    category_id = fk_column("tournament_categories", ondelete="SET NULL")
    player_id = fk_column("players")
    team_id = fk_column("tournament_teams")
    display_name = text_column(required=True)
    created_at = stamp_column()


class CategoryStartNumber(db.Model):
    __tablename__ = "category_start_numbers"
    __table_args__ = (
        db.UniqueConstraint("category_id", "kind", "competitor_id"),
        db.UniqueConstraint("category_id", "kind", "start_number"),
        db.Index("idx_category_start_numbers_tid", "tournament_id"),
        AI,
    )
    id = id_column()
    tournament_id = int_column(required=True)
    category_id = fk_column("tournament_categories", required=True)
    kind = text_column(required=True)
    competitor_id = int_column(required=True)
    start_number = int_column(required=True)


class CategoryStartNumberCounter(db.Model):
    __tablename__ = "category_start_number_counters"
    category_id = pk_column("tournament_categories")
    kind = db.Column(db.Text, primary_key=True)
    last_number = int_column(required=True, default=0, expression="0")


class PlayerClassification(db.Model):
    __tablename__ = "player_classifications"
    __table_args__ = (
        db.Index("idx_player_classifications_player", "global_player_id", "effective_date"),
        AI,
    )
    id = id_column()
    global_player_id = fk_column("global_players", required=True)
    classification = text_column(required=True)
    previous_classification = text_column(required=True, default="", expression="''")
    effective_date = text_column(required=True, default="", expression="''")
    source = text_column(required=True)
    tournament_id = fk_column("tournaments", ondelete="SET NULL")
    status = text_column(required=True, default="confirmed", expression="'confirmed'")
    note = text_column(required=True, default="", expression="''")
    created_at = stamp_column()


class ClassificationReview(db.Model):
    __tablename__ = "classification_reviews"
    tournament_id = pk_column("tournaments")
    global_player_id = pk_column("global_players")
    decision = text_column(required=True)
    classification = text_column(required=True, default="", expression="''")
    created_at = stamp_column()


class FinalPlacing(db.Model):
    __tablename__ = "final_placings"
    tournament_id = pk_column("tournaments")
    player_id = pk_column("players")
    band = text_column(required=True)


class TournamentTitle(db.Model):
    __tablename__ = "tournament_titles"
    tournament_id = db.Column(
        db.Integer, db.ForeignKey("tournaments.id", ondelete="CASCADE"), primary_key=True, nullable=True,
    )
    scope = text_column(required=True)
    override = text_column(default="", expression="''")


class TournamentLock(db.Model):
    __tablename__ = "tournament_locks"
    tournament_id = db.Column(
        db.Integer, db.ForeignKey("tournaments.id", ondelete="CASCADE"), primary_key=True, nullable=True,
    )
    visibility_lock = text_column(required=True, default="", expression="''")


class TournamentCourtStream(db.Model):
    __tablename__ = "tournament_court_streams"
    __table_args__ = (db.Index("idx_court_streams_date", "stream_date"),)
    tournament_id = pk_column("tournaments")
    kort_id = db.Column(db.Text, primary_key=True)
    stream_date = db.Column(db.Text, primary_key=True)
    url = text_column(required=True, default="", expression="''")
    updated_at = stamp_column()


class PlayerReview(db.Model):
    __tablename__ = "player_reviews"
    __table_args__ = AI
    id = id_column()
    global_player_id = fk_column("global_players", required=True)
    account_id = db.Column(db.Integer)
    account_email = text_column(required=True, default="", expression="''")
    before = text_column(required=True, default="{}", expression="'{}'")
    after = text_column(required=True, default="{}", expression="'{}'")
    status = text_column(required=True, default="pending", expression="'pending'")
    created_at = text_column(required=True)
    decided_at = db.Column(db.Text)


class PlayerDataRestriction(db.Model):
    __tablename__ = "player_data_restrictions"
    global_player_id = db.Column(
        db.Integer, db.ForeignKey("global_players.id", ondelete="CASCADE"), primary_key=True, nullable=True
    )
    birth_date = int_column(required=True, default=0, expression="0")
    photo = int_column(required=True, default=0, expression="0")
    country = int_column(required=True, default=0, expression="0")
    profile_hidden = int_column(required=True, default=0, expression="0")


class PushSubscription(db.Model):
    __tablename__ = "push_subscriptions"
    __table_args__ = (
        db.Index("idx_push_subscriptions_court", "court_id"),
        db.Index("idx_push_subscriptions_series", "series_id"),
        AI,
    )
    id = id_column()
    endpoint = text_column(required=True, unique=True)
    p256dh = text_column(required=True)
    auth = text_column(required=True)
    court_id = db.Column(db.Text)
    lang = text_column(required=True, default="pl", expression="'pl'")
    created_at = stamp_column()
    last_sent_at = db.Column(db.Text)
    notify_match_start = int_column(required=True, default=1, expression="1")
    notify_plan = int_column(required=True, default=1, expression="1")
    notify_change = int_column(required=True, default=1, expression="1")
    notify_reminder = int_column(required=True, default=0, expression="0")
    notify_delay = int_column(required=True, default=0, expression="0")
    reminder_minutes = int_column(required=True, default=30, expression="30")
    series_id = fk_column("series")


class PushSubscriptionPlayer(db.Model):
    __tablename__ = "push_subscription_players"
    __table_args__ = (db.Index("idx_push_subscription_players_key", "player_key"),)
    subscription_id = pk_column("push_subscriptions")
    player_key = db.Column(db.Text, primary_key=True)
    player_name = text_column(required=True, default="", expression="''")


class PushSentLog(db.Model):
    __tablename__ = "push_sent_log"
    schedule_id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.Text, primary_key=True)
    sent_at = db.Column(db.Text, nullable=False, default=utc_now_iso, server_default=NOW)


class UmpireDevice(db.Model):
    __tablename__ = "umpire_devices"
    android_id = db.Column(db.Text, primary_key=True, nullable=True)
    manufacturer = text_column(default="", expression="''")
    model = text_column(default="", expression="''")
    device = text_column(default="", expression="''")
    platform = text_column(default="", expression="''")
    last_court_id = text_column(default="", expression="''")
    sticker = text_column(default="", expression="''")
    last_seen = stamp_column()
    battery_level = db.Column(db.Integer)
    is_charging = db.Column(db.Integer)
    app_version = text_column(default="", expression="''")
    battery_alert_percent = db.Column(db.Integer)
    battery_alert_active = int_column(default=0, expression="0")
    is_test = int_column(default=0, expression="0")


class PanicThread(db.Model):
    __tablename__ = "panic_threads"
    token = db.Column(db.Text, primary_key=True, nullable=True)
    android_id = text_column(default="", expression="''")
    created_at = stamp_column()


class PanicMessage(db.Model):
    __tablename__ = "panic_messages"
    __table_args__ = AI
    id = id_column()
    token = text_column(required=True)
    direction = text_column(required=True)
    body = text_column(required=True)
    waha_id = text_column(default="", expression="''")
    chat_id = text_column(default="", expression="''")
    created_at = stamp_column()


class PanicRecipient(db.Model):
    __tablename__ = "panic_recipients"
    __table_args__ = AI
    id = id_column()
    name = text_column(required=True)
    chat_id = text_column(required=True)
    enabled = int_column(required=True, default=1, expression="1")
    created_at = stamp_column()


