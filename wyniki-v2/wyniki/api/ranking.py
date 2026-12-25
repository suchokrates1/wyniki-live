"""Public ranking of the series this host belongs to."""
from __future__ import annotations

from flask import Blueprint, request

from ..services.ranking_public import public_ranking
from ..utils import json_no_cache
from .request_series import current_series_id

blueprint = Blueprint("ranking", __name__)


def _limit_arg() -> int | None:
    raw = request.args.get("limit")
    if raw is None or str(raw).strip() == "":
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 1 else None


@blueprint.route("/api/ranking", methods=["GET"])
def get_ranking():
    """Newest published ranking of this series host. Without a series host or a ranking: ranking null. ?category= keeps one category. ?limit=N keeps places 1 to N, and a tie on place N stays in. Each row has name, country and profile_hidden from the player list."""
    ranking = public_ranking(
        current_series_id(),
        category=(request.args.get("category") or "").strip() or None,
        limit=_limit_arg(),
    )
    return json_no_cache({"ranking": ranking})
