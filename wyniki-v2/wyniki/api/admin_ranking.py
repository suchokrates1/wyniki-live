"""The ranking of a series in the admin panel: rules, a preview and publishing. Behind the admin guard in app.py."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, jsonify, request

from ..database import published_rankings, ranking_rules, series
from ..services.ranking_draft import Draft, draft_ranking
from ..services.ranking_engine import RulesError, parse_rules
from ..services.ranking_validate import validate_ranking_file

blueprint = Blueprint("admin_ranking", __name__, url_prefix="/admin/api/series/<int:series_id>/ranking")


@blueprint.before_request
def _series_must_exist():
    if not published_rankings.series_exists((request.view_args or {}).get("series_id", 0)):
        return jsonify({"error": "Series not found"}), 404
    return None


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _rule_problems(error: RulesError) -> list[dict[str, str]]:
    found = []
    for problem in error.problems:
        path, separator, message = problem.partition(": ")
        found.append({"path": path, "message": message} if separator else {"path": "", "message": problem})
    return found


def _bad_rules(error: RulesError):
    return jsonify({"error": "Invalid rules", "problems": _rule_problems(error)}), 400


@blueprint.route("", methods=["GET"])
def overview(series_id: int):
    stored = ranking_rules.newest_rules(series_id)
    return jsonify({
        "rules": stored["rules"] if stored else None,
        "rules_saved_at": stored["saved_at"] if stored else None,
        "tournaments": series.series_tournaments(series_id),
        "publications": published_rankings.list_publications(series_id),
    })


@blueprint.route("/rules", methods=["PUT"])
def save_rules(series_id: int):
    given = _body().get("rules")
    rules = given if isinstance(given, dict) else {}
    try:
        parse_rules(rules)
    except RulesError as error:
        return _bad_rules(error)
    stored = ranking_rules.save_rules(series_id, rules)
    return jsonify({"rules": stored["rules"], "rules_saved_at": stored["saved_at"]})


def _draft(series_id: int, data: dict) -> tuple[Draft | None, tuple | None]:
    try:
        as_of = date.fromisoformat(str(data.get("as_of") or ""))
    except ValueError:
        return None, (jsonify({"error": "A date is required"}), 400)
    stored = ranking_rules.newest_rules(series_id)
    if stored is None:
        return None, (jsonify({"error": "No rules"}), 409)
    try:
        rules = parse_rules(stored["rules"])
    except RulesError as error:
        return None, _bad_rules(error)
    draft = draft_ranking(series_id, rules, as_of, is_sample=data.get("is_sample") is True)
    return (draft, None) if draft else (None, (jsonify({"error": "Series not found"}), 404))


def _named(draft: Draft) -> dict:
    """The draft with names, which a ranking file leaves to the player database."""
    categories = draft.document["categories"]
    wanted = {row["global_player_id"] for item in categories for row in item["rows"]}
    wanted |= {problem.player_id for problem in draft.problems if problem.player_id}
    people = published_rankings.ranking_player_rows(sorted(wanted))
    names = {player: person["name"] for player, person in people.items()}
    return {
        "as_of": draft.document["as_of"],
        "is_sample": draft.document["is_sample"],
        "fingerprint": draft.fingerprint,
        "result_count": draft.result_count,
        "categories": [
            {**item, "rows": [{**row, "name": names.get(row["global_player_id"], "")} for row in item["rows"]]}
            for item in categories
        ],
        "problems": [
            {"code": problem.code, "player": names.get(problem.player_id or 0) or problem.player,
             "tournament": problem.tournament, "draw": problem.draw, "value": problem.value}
            for problem in draft.problems
        ],
    }


@blueprint.route("/preview", methods=["POST"])
def preview(series_id: int):
    """Works the ranking out and stores nothing."""
    draft, refused = _draft(series_id, _body())
    return refused if draft is None else jsonify(_named(draft))


@blueprint.route("/publish", methods=["POST"])
def publish(series_id: int):
    """Publishes exactly the previewed ranking: with other results or rules since, it is refused."""
    data = _body()
    draft, refused = _draft(series_id, data)
    if draft is None:
        return refused
    if data.get("fingerprint") != draft.fingerprint:
        return jsonify({"error": "The ranking has changed since the preview"}), 409
    meta, errors = validate_ranking_file(series_id, draft.document)
    if errors:
        return jsonify({"error": "The ranking cannot be published", "details": errors}), 400
    if not any(category["rows"] for category in meta["payload"]["categories"]):
        return jsonify({"error": "The ranking is empty"}), 400
    published_rankings.insert_published_ranking(
        series_id, meta["as_of"], meta["payload"], is_sample=meta["is_sample"])
    return jsonify({"publications": published_rankings.list_publications(series_id)}), 201


@blueprint.route("/publications/<int:ranking_id>", methods=["DELETE"])
def withdraw(series_id: int, ranking_id: int):
    """Deletes one publication; the page then shows the one before it, or no ranking."""
    if not published_rankings.delete_publication(series_id, ranking_id):
        return jsonify({"error": "Publication not found"}), 404
    return jsonify({"publications": published_rankings.list_publications(series_id)})
