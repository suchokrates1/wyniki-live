"""Courts API endpoints."""
from flask import Blueprint, jsonify, request

from ..services.court_manager import serialize_public_snapshot
from ..database import first_row_where, get_row
from ..db_models import Match, MatchStatistics, Player, Tournament
from ..config import logger
from ..utils import json_no_cache as _json_no_cache
from .request_series import current_series_id

blueprint = Blueprint('courts', __name__, url_prefix='/api')


def _active_series(series_id: int | None = None) -> list[dict]:
    """The series of the tournament being played: the live page shows its logo by the name."""
    from ..database import get_active_tournament_id
    from ..database.series import public_series_of
    tournament_id = get_active_tournament_id(public_only=True, series_id=series_id)
    return public_series_of([tournament_id]).get(int(tournament_id), []) if tournament_id else []


@blueprint.route('/snapshot')
def snapshot():
    """Get current state of all courts."""
    try:
        from ..database import fetch_courts, get_active_tournament_name
        from ..services.court_manager import refresh_courts_from_db
        series_id = current_series_id()
        refresh_courts_from_db(fetch_courts(active_only=True))
        configured_courts = [
            court
            for court in fetch_courts(active_only=True, public_only=True, series_id=series_id)
            if not str(court.get("kort_id") or "").lower().startswith("review-")
        ]
        public_court_ids = {str(court.get("kort_id")) for court in configured_courts}
        courts_data = {
            kort_id: court
            for kort_id, court in serialize_public_snapshot().items()
            if str(kort_id) in public_court_ids
        }
        tournament_names = sorted({
            court.get("tournament_name") for court in configured_courts if court.get("tournament_name")
        })
        tournament_name = (
            tournament_names[0] if len(tournament_names) == 1
            else get_active_tournament_name(public_only=True, series_id=series_id)
        )
        series = _active_series(series_id)
        if series_id is not None:
            series = [item for item in series if int(item.get("id") or 0) == int(series_id)]
        return _json_no_cache({
            "courts": courts_data,
            "tournament_name": tournament_name,
            "tournament_names": tournament_names,
            "tournament_series": series,
        })
    except Exception as e:
        logger.error("snapshot_failed", error=str(e))
        return _json_no_cache({"error": "Internal error"}, 500)


HISTORY_PAGE_MAX = 500


def history_page_args(default_limit: int) -> tuple[int, int]:
    """?limit= and ?offset= for history pages; out-of-range values are clamped, not rejected."""
    limit = request.args.get("limit", type=int)
    offset = request.args.get("offset", type=int)
    limit = default_limit if limit is None else max(1, min(limit, HISTORY_PAGE_MAX))
    return limit, max(0, offset or 0)


@blueprint.route('/history')
def history():
    """Get match history, optionally filtered by tournament."""
    from ..database import get_active_tournament_id, fetch_court_history
    from ..database.series import tournament_in_series
    from ..config import settings
    series_id = current_series_id()
    tournament_id = request.args.get("tournament_id", type=int)
    if series_id is not None:
        if tournament_id is not None:
            if not tournament_in_series(tournament_id, [series_id]):
                return jsonify([])
            tid = tournament_id
        else:
            tid = get_active_tournament_id(public_only=True, series_id=series_id)
            if not tid:
                return jsonify([])
    else:
        tid = tournament_id if tournament_id is not None else get_active_tournament_id(public_only=True)
    limit, offset = history_page_args(settings.match_history_size)
    history_data = fetch_court_history(
        limit=limit,
        offset=offset,
        tournament_id=tid,
        public_only=True,
        series_id=series_id,
    )
    return jsonify(history_data)


@blueprint.route('/match-stats/<int:match_id>')
def match_stats(match_id: int):
    """Get match statistics for Details button in history."""
    match_record = get_row(Match, match_id)
    series_id = current_series_id()
    if series_id is not None:
        from ..database.series import tournament_in_series

        if not match_record or not match_record.tournament_id or not tournament_in_series(
            int(match_record.tournament_id), [series_id]
        ):
            return jsonify({"error": "Statistics not found"}), 404
    if match_record and match_record.tournament_id:
        tournament = get_row(Tournament, match_record.tournament_id)
        if tournament and (
            int(tournament.is_public or 0) != 1
            or int(tournament.stats_enabled or 0) != 1
            or int(tournament.is_simulation or 0) == 1
        ):
            return jsonify({"error": "Statistics not found"}), 404

    stats = first_row_where(MatchStatistics, match_id=match_id)
    if not stats:
        return jsonify({"error": "Statistics not found"}), 404
    data = stats.to_dict()
    # Enrich with match timestamps
    if match_record:
        data["started_at"] = match_record.started_at or match_record.created_at
        data["ended_at"] = match_record.updated_at
    # Resolve winner surname to full name via Player DB
    if data.get("winner"):
        winner_name = data["winner"].strip()
        player = first_row_where(Player, last_name=winner_name)
        if player:
            data["winner"] = player.full_name
    return jsonify(data)

