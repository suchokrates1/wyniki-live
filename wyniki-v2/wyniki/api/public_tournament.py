"""Public tournament lookup: visibility, requested stage, and the series of this host."""
from flask import jsonify, request

from wyniki.database import fetch_tournament, fetch_tournaments, get_active_tournament_id

from .request_series import current_series_id, tournament_on_this_host


def public_tournament_or_404(tid: int):
    tournament = fetch_tournament(tid)
    if not tournament:
        return None, (jsonify({"error": "Tournament not found"}), 404)
    if not tournament_on_this_host(int(tournament["id"])):
        return None, (jsonify({"error": "Tournament not found"}), 404)
    if int(tournament.get("is_public") or 0) == 1 and int(tournament.get("is_simulation") or 0) != 1:
        return tournament, None
    expected_key = str(tournament.get("access_key") or "").strip()
    provided_key = str(request.args.get("access_key") or request.args.get("key") or "").strip()
    if expected_key and provided_key == expected_key:
        return tournament, None
    return None, (jsonify({"error": "Tournament not found"}), 404)


def _requested_stage() -> int | None:
    raw = request.args.get("etap") or request.args.get("stage")
    if raw is None:
        return None
    text = str(raw).strip().lower().replace("etap", "").replace("stage", "")
    if not text:
        return None
    try:
        stage = int(text)
    except ValueError:
        return None
    return stage if 1 <= stage <= 4 else None


def _simulation_base_name(name: str) -> str:
    lowered = name.lower()
    for marker in (" — etap ", " - etap "):
        index = lowered.rfind(marker)
        if index > -1 and lowered[index + len(marker):].strip().isdigit():
            return name[:index]
    return name


def resolve_requested_stage(tournament: dict):
    stage = _requested_stage()
    if not stage or stage == 1 or int(tournament.get("is_simulation") or 0) != 1:
        return tournament, None

    base_name = _simulation_base_name(str(tournament.get("name") or ""))
    expected_name = f"{base_name} — etap {stage}"
    series_id = current_series_id()
    candidates = fetch_tournaments(series_id=series_id) if series_id is not None else fetch_tournaments()
    for candidate in candidates:
        if candidate.get("name") == expected_name:
            return candidate, None
    return None, (jsonify({"error": "Tournament stage not found"}), 404)


def active_public_tournament_id() -> int | None:
    """The active public tournament of this host's series, or of the whole site."""
    return get_active_tournament_id(public_only=True, series_id=current_series_id())
