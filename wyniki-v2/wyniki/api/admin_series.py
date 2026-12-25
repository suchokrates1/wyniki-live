"""Series and their people, as the admin sets them up. Behind the admin guard in app.py."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from ..database import accounts, push_subscriptions, series, series_access, series_plan
from ..database.tournaments import fetch_tournament
from ..services import series_logo
from ..services.account_invites import invite_link, send_invite

blueprint = Blueprint("admin_series", __name__, url_prefix="/admin/api/series")


def _body() -> dict:
    return request.get_json(silent=True) or {}


def _not_found():
    return jsonify({"error": "Series not found"}), 404


@blueprint.route("", methods=["GET"])
def list_all():
    return jsonify(series.list_series())


@blueprint.route("/settings", methods=["GET"])
def settings_get():
    return jsonify({"contact_email": series_plan.contact_email()})


@blueprint.route("/settings", methods=["PUT"])
def settings_put():
    address = str(_body().get("contact_email") or "").strip()
    if address and ("@" not in address or "." not in address.split("@")[-1]):
        return jsonify({"error": "A valid e-mail is required"}), 400
    return jsonify({"contact_email": series_plan.set_contact_email(address)})


@blueprint.route("", methods=["POST"])
def create():
    data = _body()
    name = str(data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Name is required"}), 400
    series_id = series.create_series(
        name, slug=str(data.get("slug") or ""), country=str(data.get("country") or ""),
        website=str(data.get("website") or ""), valid_until=str(data.get("valid_until") or ""),
    )
    series.update_series(series_id, {key: data[key] for key in ("max_tournaments_per_year", "max_courts") if key in data})
    return jsonify(series.get_series(series_id)), 201


@blueprint.route("/<int:series_id>", methods=["PUT", "PATCH"])
def update(series_id: int):
    if not series.get_series(series_id):
        return _not_found()
    data = _body()
    pending_host = None
    if "host" in data:
        from ..database.series_host import HostTaken, InvalidHost, ensure_host_free

        try:
            pending_host = ensure_host_free(series_id, data.get("host"))
        except InvalidHost as err:
            return jsonify({"error": err.reason}), 400
        except HostTaken:
            return jsonify({"error": "Host already used"}), 409
    from ..database.series_brand import set_brand_text
    from ..services.series_brand import InvalidBrand, prepare, wants_brand
    from ..services.series_colour import InvalidColour

    pending_brand = None
    if wants_brand(data):
        try:
            pending_brand = prepare(data)
        except (InvalidBrand, InvalidColour) as err:
            return jsonify({"error": err.reason}), 400
    if pending_host is not None:
        from ..database.series_host import HostTaken, set_series_host

        try:
            set_series_host(series_id, pending_host)
        except HostTaken:
            return jsonify({"error": "Host already used"}), 409
    if pending_brand:
        set_brand_text(series_id, pending_brand)
    series.update_series(series_id, data)
    return jsonify(series.get_series(series_id))


@blueprint.route("/<int:series_id>", methods=["DELETE"])
def delete(series_id: int):
    push_subscriptions.delete_subscriptions_of_series(series_id)
    if not series.delete_series(series_id):
        return _not_found()
    return jsonify({"success": True})


@blueprint.route("/<int:series_id>/logo", methods=["POST"])
def logo_upload(series_id: int):
    item = series.get_series(series_id)
    if not item:
        return _not_found()
    field = series_logo.field_for(request.args.get("variant"))
    body, status = series_logo.save(series_id, item["slug"], request.files.get("logo"), field)
    return jsonify(body), status


@blueprint.route("/<int:series_id>/logo", methods=["DELETE"])
def logo_remove(series_id: int):
    if not series.get_series(series_id):
        return _not_found()
    return jsonify(series_logo.remove(series_id, series_logo.field_for(request.args.get("variant"))))


@blueprint.route("/<int:series_id>/icon", methods=["POST"])
def icon_upload(series_id: int):
    """Stores the square PNG used as the series site icon."""
    item = series.get_series(series_id)
    if not item:
        return _not_found()
    from ..services import series_icon

    body, status = series_icon.save(series_id, item["slug"], request.files.get("icon"))
    return jsonify(body), status


@blueprint.route("/<int:series_id>/icon", methods=["DELETE"])
def icon_remove(series_id: int):
    """Takes the series site icon away."""
    if not series.get_series(series_id):
        return _not_found()
    from ..services import series_icon

    return jsonify(series_icon.remove(series_id))


@blueprint.route("/<int:series_id>/members", methods=["POST"])
def add_member(series_id: int):
    item = series.get_series(series_id)
    if not item:
        return _not_found()
    data = _body()
    email = accounts.normalize_email(data.get("email"))
    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "A valid e-mail is required"}), 400
    account_id = accounts.ensure_account(email, str(data.get("name") or ""), data.get("language"))
    series.add_member(series_id, account_id, str(data.get("role") or "editor"))
    if "tournament_ids" in data:
        series_access.set_granted(series_id, account_id, data["tournament_ids"])
    return jsonify(_invite(account_id, item["name"])), 201


@blueprint.route("/<int:series_id>/members/<int:account_id>/invite", methods=["POST"])
def reinvite(series_id: int, account_id: int):
    item = series.get_series(series_id)
    if not item or not any(member["id"] == account_id for member in item["members"]):
        return _not_found()
    return jsonify(_invite(account_id, item["name"]))


def _invite(account_id: int, series_name: str) -> dict:
    account = accounts.get_account(account_id)
    if account is None:
        raise LookupError(f"account {account_id}")
    link = invite_link(account_id)
    emailed = send_invite(account, series_name, link)
    return {"account": account, "invite_url": link, "emailed": emailed}


@blueprint.route("/<int:series_id>/members/<int:account_id>", methods=["PUT", "PATCH"])
def update_member(series_id: int, account_id: int):
    item = series.get_series(series_id)
    if not item or not any(member["id"] == account_id for member in item["members"]):
        return _not_found()
    data = _body()
    if "role" in data:
        series.add_member(series_id, account_id, str(data["role"]))
    if "disabled" in data:
        accounts.set_disabled(account_id, bool(data["disabled"]))
    if "language" in data:
        accounts.set_language(account_id, data["language"])
    if "tournament_ids" in data:
        series_access.set_granted(series_id, account_id, data["tournament_ids"])
    return jsonify(series.get_series(series_id) or {})


@blueprint.route("/<int:series_id>/members/<int:account_id>", methods=["DELETE"])
def remove_member(series_id: int, account_id: int):
    if not series.remove_member(series_id, account_id):
        return _not_found()
    return jsonify({"success": True})


@blueprint.route("/<int:series_id>/tournaments/<int:tournament_id>", methods=["PUT"])
def attach(series_id: int, tournament_id: int):
    if not series.get_series(series_id):
        return _not_found()
    if not fetch_tournament(tournament_id):
        return jsonify({"error": "Tournament not found"}), 404
    data = _body()
    # what the request leaves out stays as it is: a new tier must not switch the counting back on
    known = next((row for row in series.series_tournaments(series_id) if row["id"] == tournament_id), {})
    counts = data.get("counts_for_ranking", known.get("counts_for_ranking", 1))
    series.attach_tournament(series_id, tournament_id, str(data.get("tier", known.get("tier")) or ""), counts not in (False, 0))
    return jsonify(series.get_series(series_id))


@blueprint.route("/<int:series_id>/tournaments/<int:tournament_id>", methods=["DELETE"])
def detach(series_id: int, tournament_id: int):
    if not series.detach_tournament(series_id, tournament_id):
        return _not_found()
    return jsonify({"success": True})
