"""Office slot list, public tournament payload, password check, and the post-login dashboard."""
from __future__ import annotations

from werkzeug.security import check_password_hash

from ..database import fetch_tournaments, get_row
from ..db_models import Tournament
from . import login_throttle
from .api_auth import issue_office_token
from .office_dashboard import _build_office_dashboard


def office_slot_tournaments() -> list[dict]:
    office_tournaments = [
        tournament
        for tournament in fetch_tournaments()
        if int(tournament.get('active') or 0) == 1 or int(tournament.get('is_simulation') or 0) == 1
    ]
    office_tournaments = sorted(office_tournaments, key=lambda tournament: str(tournament.get('name') or ''))
    office_tournaments = sorted(office_tournaments, key=lambda tournament: str(tournament.get('start_date') or ''), reverse=True)
    office_tournaments = sorted(office_tournaments, key=lambda tournament: 0 if int(tournament.get('active') or 0) == 1 else 1)
    return office_tournaments


def office_tournament_payload(tournament: dict, slot: int) -> dict:
    return {
        'id': int(tournament['id']),
        'slot': int(slot),
        'name': tournament['name'],
        'logo_path': tournament.get('logo_path'),
        'active': bool(int(tournament.get('active') or 0)),
        'is_simulation': bool(int(tournament.get('is_simulation') or 0)),
        'start_date': tournament.get('start_date') or '',
        'end_date': tournament.get('end_date') or '',
        'has_office_password': bool(int(tournament.get('has_office_password') or 0)),
    }


def resolve_office_tournament_slot(slot: int) -> dict | None:
    office_tournaments = office_slot_tournaments()
    if slot < 1 or slot > len(office_tournaments):
        return None
    return office_tournaments[slot - 1]


def list_office_tournaments() -> dict:
    return {
        'tournaments': [
            office_tournament_payload(tournament, index)
            for index, tournament in enumerate(office_slot_tournaments(), start=1)
        ],
    }


def office_session_payload(tournament: dict, slot: int) -> dict:
    return {'slot': int(slot), 'tournament': office_tournament_payload(tournament, slot)}


def office_slot_meta_payload(tournament: dict, slot: int) -> dict:
    return {
        'slot': int(slot),
        'tournament': office_tournament_payload(tournament, slot),
    }


def authenticate_office(slot: int, tournament: dict, read_payload):
    """Check the office password and return the login body, or an error / throttle refusal.

    ``read_payload`` is called only after the throttle check, matching the original
    handler: a refused client is not asked for a body. Returns ``("throttle", refused)``,
    ``("error", message, status)``, or ``("ok", body)``.
    """
    tournament_id = int(tournament['id'])
    tournament_model = get_row(Tournament, tournament_id)
    office_password_hash = (tournament_model.office_password_hash or '').strip() if tournament_model else ''
    if not office_password_hash:
        return ("error", "Office password is not configured for this tournament", 409)

    refused = login_throttle.refusal("office")
    if refused:
        return ("throttle", refused)
    payload = read_payload()
    password = (payload.get('password') or '').strip()
    if not password or not check_password_hash(office_password_hash, password):
        login_throttle.note_failure("office")
        return ("error", "Invalid office password", 403)
    login_throttle.forget("office")
    return ("ok", {
        "token": issue_office_token(slot, tournament_id),
        "slot": slot,
        "tournament": office_tournament_payload(tournament, slot),
        "dashboard": _build_office_dashboard(tournament_id),
    })


def office_dashboard_payload(tournament_id: int) -> dict:
    return _build_office_dashboard(tournament_id)
