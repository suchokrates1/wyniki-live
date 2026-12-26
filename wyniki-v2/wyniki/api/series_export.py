"""Download one series as CSV and JSON. Admin, or an organizer with the whole series."""
from __future__ import annotations

from flask import Blueprint, Response, g, jsonify

from ..config import logger
from ..database.series_export import series_header
from ..services.series_export import build_export
from ..services.series_export_zip import download_name, zip_bytes
from .organizer_common import guarded_blueprint
from ..services import organizer_auth as auth

admin_blueprint = Blueprint("admin_series_export", __name__, url_prefix="/admin/api/series")
organizer_blueprint = guarded_blueprint("organizer_series_export", "/organizer/api")


def _missing():
    return jsonify({"error": "Series not found"}), 404


def _zip_response(series_id: int, who: str):
    header = series_header(series_id)
    if header is None:
        return _missing()
    payload = build_export(series_id)
    if payload is None:
        return _missing()
    body = zip_bytes(payload)
    counts = payload["counts"]
    logger.info(
        "series_export",
        series_id=int(series_id),
        account=who,
        tournaments=counts["tournaments"],
        players=counts["players"],
        matches=counts["matches"],
        placings=counts["placings"],
    )
    response = Response(body, mimetype="application/zip")
    response.headers["Content-Disposition"] = f'attachment; filename="{download_name(header["slug"])}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@admin_blueprint.route("/<int:series_id>/export", methods=["GET"])
def admin_export(series_id: int):
    """ZIP of the series tournaments, players, matches and placings."""
    return _zip_response(series_id, "admin")


@organizer_blueprint.route("/series/<int:series_id>/export", methods=["GET"])
def organizer_export(series_id: int):
    """ZIP of the series, for an account that runs the whole series."""
    denied = auth.require_series_wide(series_id)
    if denied:
        return denied
    who = str(g.account["id"])
    return _zip_response(series_id, who)
