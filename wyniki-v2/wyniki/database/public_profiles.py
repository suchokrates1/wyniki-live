"""What the public player profile is built from: entries and finished matches that count.

A tournament counts when it is public, is not a simulation, and has statistics turned
on. That rule lived in the admin blueprint beside the queries it filtered; both belong
here, so a handler asks for "the matches that count" instead of spelling it out again.
"""
from __future__ import annotations


from sqlalchemy import func

from ..db_models import GlobalPlayer, Match, Player, Tournament, db
from ..orm_tables import SeriesTournament


def _series_filters(series_id: int | None) -> tuple:
    """Tournaments of one series. None means every tournament, which is today's public site."""
    if series_id is None:
        return ()
    return (
        Tournament.id.in_(
            db.session.query(SeriesTournament.tournament_id).filter(SeriesTournament.series_id == int(series_id))
        ),
    )


def website_tournament_filter():
    """Public, and not one of the simulations the app store robot plays in."""
    return (Tournament.is_public == 1) & (func.coalesce(Tournament.is_simulation, 0) == 0)


def website_stats_filter():
    """The same, and counting towards the players' statistics."""
    return website_tournament_filter() & (Tournament.stats_enabled == 1)


class ProfileMatch:
    """One finished match, with the field names the profile already reads."""

    def __init__(self, match: Match):
        self.id = match.id
        self.match_id = match.id
        self.player_a = match.player1_name
        self.player_b = match.player2_name
        self.entrant_a = match.entrant1_id
        self.entrant_b = match.entrant2_id
        self.winner_entrant = match.winner_entrant_id
        self.winner_name = match.winner_name
        self.phase = match.phase
        self.category = match.category
        self.ended_ts = match.finished_at or match.updated_at
        self.duration_seconds = match.duration_seconds or 0
        self.sets_history = match.sets_history
        self.score_a = None
        self.score_b = None
        self.tournament_id = match.tournament_id


def _counting_finished():
    """A finished match with no tournament is from before they were recorded; it counts."""
    return (
        db.session.query(Match)
        .outerjoin(Tournament, Match.tournament_id == Tournament.id)
        .filter(Match.status == "finished")
        .filter(func.lower(func.coalesce(Match.finish_reason, "normal")) != "test")
        .filter((Match.tournament_id.is_(None)) | website_stats_filter())
    )


def entries_in_counting_tournaments(series_id: int | None = None) -> list[Player]:
    """Every entry of every counting tournament, newest tournament first."""
    return (
        db.session.query(Player)
        .join(Tournament)
        .filter(website_stats_filter(), *_series_filters(series_id))
        .order_by(Tournament.start_date.desc(), Tournament.id.desc(), Player.id.desc())
        .all()
    )


def counting_entries_of_global_player(global_player_id: int, series_id: int | None = None) -> list[Player]:
    return (
        db.session.query(Player)
        .join(Tournament)
        .filter(Player.global_player_id == global_player_id, website_stats_filter(), *_series_filters(series_id))
        .all()
    )


def counting_entries_named(first_name: str | None, last_name: str, series_id: int | None = None) -> list[Player]:
    """Entries of someone who was never linked to the shared base."""
    return (
        db.session.query(Player)
        .join(Tournament)
        .filter(
            Player.last_name == last_name, Player.first_name == first_name, website_stats_filter(), *_series_filters(series_id)
        )
        .all()
    )


def counting_matches_of(match_ids, series_id: int | None = None) -> list[ProfileMatch]:
    """The counting finished matches among these ids, newest end first."""
    ids = sorted({int(mid) for mid in match_ids if mid})
    if not ids:
        return []
    query = _counting_finished().filter(Match.id.in_(ids))
    if series_id is not None:
        query = query.filter(Match.tournament_id.isnot(None), *_series_filters(series_id))
    rows = query.order_by(func.coalesce(Match.finished_at, Match.updated_at).desc()).all()
    return [ProfileMatch(row) for row in rows]


def phases_of_matches(match_ids) -> dict[int, str]:
    """The phase each of these matches was played in."""
    ids = [int(mid) for mid in match_ids if mid]
    if not ids:
        return {}
    return {
        row.id: (row.phase or "")
        for row in db.session.query(Match).filter(Match.id.in_(ids)).all()
    }


def counting_tournament_ids(series_id: int | None = None) -> set[int]:
    """Tournaments the public may be shown at all."""
    return {row.id for row in db.session.query(Tournament).filter(website_stats_filter(), *_series_filters(series_id)).all()}


def global_player_matching(first_name: str | None, last_name: str | None) -> GlobalPlayer | None:
    """The base row for a name on an entry, ignoring case and stray spaces."""
    return (
        db.session.query(GlobalPlayer)
        .filter(
            func.lower(func.trim(GlobalPlayer.first_name)) == (first_name or "").strip().lower(),
            func.lower(func.trim(GlobalPlayer.last_name)) == (last_name or "").strip().lower(),
        )
        .first()
    )
