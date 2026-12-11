"""SQLAlchemy models for database."""
from datetime import datetime, date, UTC
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.sqlite import REAL

from .services.phase_codes import GROUP_PHASE

db = SQLAlchemy()

# DDL defaults. The Python default next to each one is what an ORM insert sends,
# so a flush does not write NULL over the database default.
_EMPTY = sql_text("''")
_NOW = sql_text("CURRENT_TIMESTAMP")
_ZERO = sql_text("0")
_ONE = sql_text("1")
_AI = {"sqlite_autoincrement": True}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class GlobalPlayer(db.Model):
    """Universal player — one record per real person, across all tournaments."""
    __tablename__ = 'global_players'
    __table_args__ = _AI

    # nullable on an integer primary key: SQLite's INTEGER PRIMARY KEY is the rowid and
    # reports not-null as false unless the column also says NOT NULL. The migrations omit it.
    id = db.Column(db.Integer, primary_key=True, nullable=True)
    first_name = db.Column(db.Text, nullable=False, default='', server_default=_EMPTY)
    last_name = db.Column(db.Text, nullable=False, default='', server_default=_EMPTY)
    gender = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    birth_date = db.Column(db.Text, nullable=True)  # YYYY-MM-DD
    country = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    category = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    photo_url = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)

    # Relationships
    tournament_entries = db.relationship('Player', back_populates='global_player', lazy='dynamic')

    @property
    def full_name(self) -> str:
        fn = (self.first_name or '').strip()
        ln = (self.last_name or '').strip()
        if fn and ln:
            return f"{fn} {ln}"
        return ln or fn or ''

    @property
    def age(self):
        if not self.birth_date:
            return None
        try:
            bd = date.fromisoformat(self.birth_date)
            today = date.today()
            return today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
        except (ValueError, TypeError):
            return None

    def to_dict(self):
        return {
            'id': self.id,
            'first_name': self.first_name or '',
            'last_name': self.last_name or '',
            'full_name': self.full_name,
            'gender': self.gender or '',
            'birth_date': self.birth_date or '',
            'age': self.age,
            'country': (self.country or '').upper(),
            'category': self.category or '',
            'photo_url': self.photo_url or '',
            'notes': self.notes or '',
            'created_at': self.created_at,
        }


class Tournament(db.Model):
    """Tournament model."""
    __tablename__ = 'tournaments'
    __table_args__ = _AI

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    name = db.Column(db.Text, nullable=False)
    start_date = db.Column(db.Text, nullable=False)
    end_date = db.Column(db.Text, nullable=False)
    active = db.Column(db.Integer, default=0, server_default=_ZERO)
    location = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    city = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    country = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    logo_path = db.Column(db.Text, nullable=True)
    logo_dark_path = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    report_email = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    summary_sent_at = db.Column(db.Text, nullable=True)
    is_public = db.Column(db.Integer, default=1, server_default=_ONE)
    stats_enabled = db.Column(db.Integer, default=1, server_default=_ONE)
    is_simulation = db.Column(db.Integer, default=0, server_default=_ZERO)
    access_key = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    office_password_hash = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    language = db.Column(db.Text, nullable=False, default='pl', server_default=sql_text("'pl'"))
    table_order = db.Column(db.Text, nullable=False, default='wins_sets_games', server_default='wins_sets_games')
    results_external = db.Column(db.Integer, nullable=False, default=0, server_default=_ZERO)
    timezone = db.Column(db.Text, nullable=False, default='Europe/Warsaw', server_default='Europe/Warsaw')
    created_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)

    # Relationships. Courts have no foreign key in the migrations.
    players = db.relationship('Player', back_populates='tournament', cascade='all, delete-orphan')
    courts = db.relationship(
        'Court', back_populates='tournament', lazy='dynamic',
        primaryjoin='Court.tournament_id == Tournament.id', foreign_keys='Court.tournament_id',
    )
    
    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'start_date': self.start_date,
            'end_date': self.end_date,
            'active': self.active,
            'location': self.location or '',
            'city': self.city or '',
            'country': self.country or '',
            'logo_path': self.logo_path,
            'report_email': self.report_email or '',
            'summary_sent_at': self.summary_sent_at,
            'is_public': self.is_public,
            'stats_enabled': self.stats_enabled,
            'is_simulation': self.is_simulation,
            'access_key': self.access_key or '',
            'has_office_password': bool(self.office_password_hash),
            'language': self.language or 'pl',
            'table_order': self.table_order or 'wins_sets_games',
            'court_count': self.courts.count() if self.courts is not None else 0,
            'created_at': self.created_at
        }


class Player(db.Model):
    """Player model — tournament entry linked to a GlobalPlayer."""
    __tablename__ = 'players'
    __table_args__ = _AI

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey('tournaments.id', ondelete='CASCADE'), nullable=False)
    global_player_id = db.Column(db.Integer, db.ForeignKey('global_players.id', ondelete='SET NULL'), nullable=True)
    name = db.Column(db.Text, nullable=False)  # legacy: full name
    first_name = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    last_name = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    gender = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)  # M or F
    category = db.Column(db.Text)
    country = db.Column(db.Text)
    created_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)
    
    # Relationships
    tournament = db.relationship('Tournament', back_populates='players')
    global_player = db.relationship('GlobalPlayer', back_populates='tournament_entries')
    
    @property
    def full_name(self) -> str:
        """Return 'first_name last_name', fallback to name."""
        fn = (self.first_name or '').strip()
        ln = (self.last_name or '').strip()
        if fn and ln:
            return f"{fn} {ln}"
        if ln:
            return ln
        if fn:
            return fn
        return self.name or ''
    
    def to_dict(self):
        return {
            'id': self.id,
            'tournament_id': self.tournament_id,
            'global_player_id': self.global_player_id,
            'name': self.full_name,
            'first_name': self.first_name or '',
            'last_name': self.last_name or '',
            'gender': self.gender or '',
            'category': self.category,
            'country': self.country,
            'created_at': self.created_at
        }


class Court(db.Model):
    """Court model."""
    __tablename__ = 'courts'

    kort_id = db.Column(db.Text, primary_key=True, nullable=True)
    pin = db.Column(db.Text)
    name = db.Column(db.Text, nullable=True)
    tournament_id = db.Column(db.Integer, nullable=True)
    display_order = db.Column(db.Integer, default=0, server_default=_ZERO)
    active = db.Column(db.Integer, default=1, server_default=_ONE)

    tournament = db.relationship(
        'Tournament', back_populates='courts',
        primaryjoin='Court.tournament_id == Tournament.id', foreign_keys='Court.tournament_id',
    )
    
    def to_dict(self):
        return {
            'kort_id': self.kort_id,
            'pin': self.pin,
            'name': self.name or self.kort_id,
            'tournament_id': self.tournament_id,
            'display_order': self.display_order,
            'tournament_name': self.tournament.name if self.tournament else None,
            'active': self.active
        }


class MatchHistory(db.Model):
    """Match history model."""
    __tablename__ = 'match_history'
    __table_args__ = _AI

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    kort_id = db.Column(db.Text, nullable=False)
    ended_ts = db.Column(db.Text, nullable=False)
    duration_seconds = db.Column(db.Integer, nullable=False)
    player_a = db.Column(db.Text)
    player_b = db.Column(db.Text)
    score_a = db.Column(db.Text)
    score_b = db.Column(db.Text)
    category = db.Column(db.Text)
    phase = db.Column(db.Text, default=GROUP_PHASE, server_default=sql_text(f"'{GROUP_PHASE}'"))
    match_id = db.Column(db.Integer, nullable=True)
    stats_mode = db.Column(db.Text, nullable=True)
    sets_history = db.Column(db.Text, nullable=True)
    tournament_id = db.Column(db.Integer, nullable=True)
    finish_reason = db.Column(db.Text, nullable=True, default='normal', server_default=sql_text("'normal'"))
    winner_name = db.Column(db.Text, nullable=True)
    injured_player_name = db.Column(db.Text, nullable=True)
    result_note = db.Column(db.Text, nullable=True)
    
    def to_dict(self):
        return {
            'id': self.id,
            'kort_id': self.kort_id,
            'ended_ts': self.ended_ts,
            'duration_seconds': self.duration_seconds,
            'player_a': self.player_a,
            'player_b': self.player_b,
            'score_a': self.score_a,
            'score_b': self.score_b,
            'category': self.category,
            'phase': self.phase,
            'finish_reason': self.finish_reason or 'normal',
            'winner_name': self.winner_name,
            'injured_player_name': self.injured_player_name,
            'result_note': self.result_note,
        }


class Match(db.Model):
    """Active match model from Umpire app."""
    __tablename__ = 'matches'
    __table_args__ = (
        db.Index('idx_matches_client_uuid', 'client_match_uuid'),
        db.Index('idx_matches_schedule_id', 'schedule_id'),
        _AI,
    )

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    court_id = db.Column(db.Text, nullable=False)
    player1_name = db.Column(db.Text, nullable=False)
    player2_name = db.Column(db.Text, nullable=False)
    status = db.Column(db.Text, default='in_progress', server_default=sql_text("'in_progress'"))

    tournament_id = db.Column(db.Integer, db.ForeignKey('tournaments.id', ondelete='CASCADE'), nullable=True)
    bracket_group_id = db.Column(db.Integer, nullable=True)
    phase = db.Column(db.Text, nullable=True)
    client_match_uuid = db.Column(db.Text, nullable=True)
    schedule_id = db.Column(db.Integer, nullable=True)
    # The triggers in database/entrant_triggers.py fill these when a name is written.
    entrant1_id = db.Column(db.Integer, db.ForeignKey('entrants.id', ondelete='SET NULL'), nullable=True)
    entrant2_id = db.Column(db.Integer, db.ForeignKey('entrants.id', ondelete='SET NULL'), nullable=True)
    winner_entrant_id = db.Column(db.Integer, db.ForeignKey('entrants.id', ondelete='SET NULL'), nullable=True)
    stage = db.Column(db.Text, nullable=True)
    draw = db.Column(db.Text, nullable=True)
    round = db.Column(db.Text, nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey('tournament_categories.id', ondelete='SET NULL'), nullable=True)
    phase_coded = db.Column(db.Text, nullable=True)
    finish_reason = db.Column(db.Text, nullable=True, default='normal', server_default=sql_text("'normal'"))
    winner_name = db.Column(db.Text, nullable=True)
    injured_player_name = db.Column(db.Text, nullable=True)
    result_note = db.Column(db.Text, nullable=True)

    # Score data stored as JSON strings
    player1_sets = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_sets = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_games = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_games = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_points = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_points = db.Column(db.Integer, default=0, server_default=_ZERO)

    sets_history = db.Column(db.Text)  # JSON string
    match_config = db.Column(db.Text, nullable=True)

    client_info = db.Column(db.Text, nullable=True)
    client_ip = db.Column(db.Text, nullable=True)
    client_country = db.Column(db.Text, nullable=True)
    client_user_agent = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)
    updated_at = db.Column(db.Text, default=utc_now_iso, onupdate=utc_now_iso, server_default=_NOW)
    started_at = db.Column(db.Text, nullable=True)
    # Set once when the match becomes finished. A later correction moves updated_at only.
    finished_at = db.Column(db.Text, nullable=True)
    # The duration the history writer stored. Statistics replace it in the public response.
    duration_seconds = db.Column(db.Integer, nullable=True)
    # Last live point state from the tablet (points, games, tiebreak, serve) — rebuilds the
    # overlay after a crash or restart; never a source for results.
    live_state = db.Column(db.Text, nullable=True)
    
    # Relationships
    statistics = db.relationship('MatchStatistics', back_populates='match', uselist=False, cascade='all, delete-orphan')
    
    def to_dict(self, bracket_warning=None, include_client_info=False):
        import json
        result = {
            'id': self.id,
            'court_id': self.court_id,
            'player1_name': self.player1_name,
            'player2_name': self.player2_name,
            'score': {
                'player1_sets': self.player1_sets,
                'player2_sets': self.player2_sets,
                'player1_games': self.player1_games,
                'player2_games': self.player2_games,
                'player1_points': self.player1_points,
                'player2_points': self.player2_points,
                'sets_history': json.loads(self.sets_history) if self.sets_history else []
            },
            'status': self.status,
            'tournament_id': self.tournament_id,
            'bracket_group_id': self.bracket_group_id,
            'phase': self.phase,
            'client_match_uuid': self.client_match_uuid,
            'schedule_id': self.schedule_id,
            'match_config': json.loads(self.match_config) if self.match_config else None,
            'finish_reason': self.finish_reason or 'normal',
            'winner_name': self.winner_name,
            'injured_player_name': self.injured_player_name,
            'result_note': self.result_note,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'started_at': self.started_at,
        }
        if bracket_warning:
            result['bracket_warning'] = bracket_warning
        if include_client_info:
            try:
                result['client_info'] = json.loads(self.client_info) if self.client_info else None
            except Exception:
                result['client_info'] = self.client_info
            result['client_ip'] = self.client_ip
            result['client_country'] = self.client_country
            result['client_user_agent'] = self.client_user_agent
        return result


class TournamentSchedule(db.Model):
    """Planned tournament match slot, optionally linked to a real match."""
    __tablename__ = 'tournament_schedule'
    __table_args__ = (
        db.Index('idx_tournament_schedule_day', 'tournament_id', 'day_date', 'sort_order'),
        db.Index('idx_tournament_schedule_court', 'tournament_id', 'court_id', 'day_date', 'scheduled_time'),
        db.Index('idx_tournament_schedule_match', 'match_id'),
        _AI,
    )

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    tournament_id = db.Column(db.Integer, db.ForeignKey('tournaments.id', ondelete='CASCADE'), nullable=False)
    day_date = db.Column(db.Text, nullable=False)
    scheduled_time = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    court_id = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    court_label = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    category_name = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    bracket_group_id = db.Column(db.Integer, nullable=True)
    group_name = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    phase = db.Column(db.Text, nullable=True, default=GROUP_PHASE, server_default=sql_text(f"'{GROUP_PHASE}'"))
    player1_name = db.Column(db.Text, nullable=False, default='', server_default=_EMPTY)
    player2_name = db.Column(db.Text, nullable=False, default='', server_default=_EMPTY)
    status = db.Column(db.Text, nullable=True, default='draft', server_default=sql_text("'draft'"))
    source_type = db.Column(db.Text, nullable=True, default='manual', server_default=sql_text("'manual'"))
    source_ref_id = db.Column(db.Integer, nullable=True)
    match_id = db.Column(db.Integer, nullable=True)
    entrant1_id = db.Column(db.Integer, db.ForeignKey('entrants.id', ondelete='SET NULL'), nullable=True)
    entrant2_id = db.Column(db.Integer, db.ForeignKey('entrants.id', ondelete='SET NULL'), nullable=True)
    stage = db.Column(db.Text, nullable=True)
    draw = db.Column(db.Text, nullable=True)
    round = db.Column(db.Text, nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey('tournament_categories.id', ondelete='SET NULL'), nullable=True)
    phase_coded = db.Column(db.Text, nullable=True)
    sort_order = db.Column(db.Integer, nullable=True, default=0, server_default=_ZERO)
    notes_public = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    notes_internal = db.Column(db.Text, nullable=True, default='', server_default=_EMPTY)
    created_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)
    updated_at = db.Column(db.Text, default=utc_now_iso, onupdate=utc_now_iso, server_default=_NOW)

    def to_dict(self):
        return {
            'id': self.id,
            'tournament_id': self.tournament_id,
            'day_date': self.day_date,
            'scheduled_time': self.scheduled_time or '',
            'court_id': self.court_id or '',
            'court_label': self.court_label or '',
            'category_name': self.category_name or '',
            'bracket_group_id': self.bracket_group_id,
            'group_name': self.group_name or '',
            'phase': self.phase or '',
            'player1_name': self.player1_name or '',
            'player2_name': self.player2_name or '',
            'status': self.status or 'draft',
            'source_type': self.source_type or 'manual',
            'source_ref_id': self.source_ref_id,
            'match_id': self.match_id,
            'sort_order': self.sort_order or 0,
            'notes_public': self.notes_public or '',
            'notes_internal': self.notes_internal or '',
            'created_at': self.created_at,
            'updated_at': self.updated_at,
        }


class MatchStatistics(db.Model):
    """Match statistics model."""
    __tablename__ = 'match_statistics'
    __table_args__ = _AI

    id = db.Column(db.Integer, primary_key=True, nullable=True)
    match_id = db.Column(db.Integer, db.ForeignKey('matches.id', ondelete='CASCADE'), nullable=False, unique=True)

    # Player 1 stats
    player1_aces = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_double_faults = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_winners = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_forced_errors = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_unforced_errors = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_first_serves = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_first_serves_in = db.Column(db.Integer, default=0, server_default=_ZERO)
    player1_first_serve_percentage = db.Column(REAL, default=0.0, server_default=sql_text("0.0"))

    # Player 2 stats
    player2_aces = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_double_faults = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_winners = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_forced_errors = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_unforced_errors = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_first_serves = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_first_serves_in = db.Column(db.Integer, default=0, server_default=_ZERO)
    player2_first_serve_percentage = db.Column(REAL, default=0.0, server_default=sql_text("0.0"))

    match_duration_ms = db.Column(db.Integer, default=0, server_default=_ZERO)
    winner = db.Column(db.Text)
    stats_mode = db.Column(db.Text)
    received_at = db.Column(db.Text, default=utc_now_iso, server_default=_NOW)
    
    # Relationships
    match = db.relationship('Match', back_populates='statistics')
    
    def to_dict(self):
        return {
            'match_id': self.match_id,
            'stats_mode': self.stats_mode,
            'player1_stats': {
                'aces': self.player1_aces,
                'double_faults': self.player1_double_faults,
                'winners': self.player1_winners,
                'forced_errors': self.player1_forced_errors,
                'unforced_errors': self.player1_unforced_errors,
                'first_serves': self.player1_first_serves,
                'first_serves_in': self.player1_first_serves_in,
                'first_serve_percentage': self.player1_first_serve_percentage
            },
            'player2_stats': {
                'aces': self.player2_aces,
                'double_faults': self.player2_double_faults,
                'winners': self.player2_winners,
                'forced_errors': self.player2_forced_errors,
                'unforced_errors': self.player2_unforced_errors,
                'first_serves': self.player2_first_serves,
                'first_serves_in': self.player2_first_serves_in,
                'first_serve_percentage': self.player2_first_serve_percentage
            },
            'match_duration_ms': self.match_duration_ms,
            'winner': self.winner,
            'received_at': self.received_at
        }


# Imported here so create_all sees every table. The classes live next door so this file
# does not have to hold them.
from .profile_report_model import ProfileReport  # noqa: E402,F401
from . import orm_tables  # noqa: E402,F401
