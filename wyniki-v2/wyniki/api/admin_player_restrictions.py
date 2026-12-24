"""Admin-only restriction of a global player's birth date, photo, country and public profile."""
from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from ..database import accounts
from ..services.player_restrictions import current_state, parse_flag_payload, set_flags

blueprint = Blueprint(
    "admin_player_restrictions",
    __name__,
    url_prefix="/admin/api/global-players",
)


def _account() -> dict:
    account_id = g.get("admin_account_id")
    if account_id is None:
        return {"id": None, "email": ""}
    return accounts.get_account(account_id) or {"id": account_id, "email": ""}


@blueprint.route("/<int:gp_id>/restrictions", methods=["GET"])
def get_restrictions(gp_id: int):
    """Current restriction flags and what setting them would affect."""
    state = current_state(gp_id)
    if state is None:
        return jsonify({"error": "Player not found"}), 404
    return jsonify(state)


@blueprint.route("/<int:gp_id>/restrictions", methods=["POST", "PUT"])
def put_restrictions(gp_id: int):
    """Set restriction flags. Omitted flags stay unchanged. Only booleans are accepted."""
    parsed, error = parse_flag_payload(request.get_json(silent=True))
    if error:
        return jsonify({"error": error}), 400
    body, status = set_flags(gp_id, parsed or {}, _account())
    return jsonify(body), status
