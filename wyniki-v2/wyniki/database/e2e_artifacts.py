"""Rows the emulator E2E run leaves behind, found and removed by their marker.

Only this package knows how an "E2E-" marker maps onto tournaments, matches,
statistics and base players; the endpoint asks for them by name. The history
list is the finished matches, in the shape the court history page already
returns, so the tablet test can still find one by match id.
"""
from __future__ import annotations

from typing import Any

from ..db_models import Court, GlobalPlayer, Match, MatchStatistics, Tournament, db
from .court_history import entries_for_finished_matches


def _named_like(marker: str) -> str:
    return f"%{marker}%"


def _match_filter(marker: str):
    like = _named_like(marker)
    return (Match.player1_name.like(like)) | (Match.player2_name.like(like))


def e2e_tournaments(marker: str) -> list[Tournament]:
    return (
        db.session.query(Tournament)
        .filter(Tournament.name.like(f"{marker}%"))
        .order_by(Tournament.id.desc())
        .all()
    )


def e2e_matches(marker: str) -> list[Match]:
    return db.session.query(Match).filter(_match_filter(marker)).order_by(Match.id.desc()).all()


def e2e_history(marker: str, match_ids: list[int]) -> list[dict[str, Any]]:
    """Finished matches of this run, as court-history entries (each has match_id)."""
    ids = {int(mid) for mid in match_ids if mid}
    ids.update(match.id for match in e2e_matches(marker) if match.status == "finished")
    return entries_for_finished_matches(sorted(ids))


def e2e_statistics(match_ids: list[int]) -> list[MatchStatistics]:
    if not match_ids:
        return []
    return db.session.query(MatchStatistics).filter(MatchStatistics.match_id.in_(match_ids)).all()


def delete_e2e_matches(match_ids: list[int]) -> tuple[int, int]:
    """Remove the statistics first, then the matches. Returns how many of each."""
    if not match_ids:
        return 0, 0
    statistics = (
        db.session.query(MatchStatistics)
        .filter(MatchStatistics.match_id.in_(match_ids))
        .delete(synchronize_session=False)
    )
    matches = db.session.query(Match).filter(Match.id.in_(match_ids)).delete(synchronize_session=False)
    return statistics, matches


def delete_e2e_history(marker: str, match_ids: list[int]) -> int:
    """Nothing separate is left to delete. The match row is the result."""
    return 0


def delete_e2e_global_players(marker: str) -> int:
    like = _named_like(marker)
    return (
        db.session.query(GlobalPlayer)
        .filter((GlobalPlayer.first_name.like(like)) | (GlobalPlayer.last_name.like(like)))
        .delete(synchronize_session=False)
    )


def matches_in_progress(court_id: str | None = None) -> list[Match]:
    """What the director's remote lists: matches a tablet still has open."""
    rows = db.session.query(Match).filter_by(status="in_progress")
    if court_id:
        rows = rows.filter_by(court_id=court_id)
    return rows.order_by(Match.updated_at.desc()).all()


def court_names(court_ids) -> dict[str, str]:
    ids = [cid for cid in court_ids if cid]
    if not ids:
        return {}
    rows: list[Any] = db.session.query(Court).filter(Court.kort_id.in_(ids)).all()
    return {row.kort_id: str(row.name or "").strip() for row in rows}
