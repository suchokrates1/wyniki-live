"""Throwaway Flask stack for the series-host Playwright suite. Host tour.example."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get("SERIES_HOST_PORT") or 18831)


def _logo_png() -> bytes:
    from io import BytesIO

    from PIL import Image

    picture = Image.new("RGB", (64, 32), (255, 255, 255))
    buf = BytesIO()
    picture.save(buf, format="PNG")
    return buf.getvalue()


def _publish_sample_ranking(database, series_id: int, tournament_id: int) -> None:
    """Invented players for the ranking tab. Not a scoring engine: places and points are written as given."""
    from wyniki.database.player_restrictions import store_flags
    from wyniki.database.published_rankings import insert_published_ranking

    categories = [
        ("B1K", "B1", "K"), ("B1M", "B1", "M"), ("B2K", "B2", "K"), ("B2M", "B2", "M"),
        ("B3K", "B3", "K"), ("B3M", "B3", "M"), ("B4K", "B4", "K"), ("B4M", "B4", "M"),
    ]
    payload_categories = []
    hidden_id = None
    for cat_index, (code, sight, gender) in enumerate(categories):
        rows = []
        count = 26 if code == "B1K" else 3
        for index in range(count):
            first = "Łukasz" if code == "B1K" and index == 0 else f"Pat{cat_index}"
            last = "Nowak" if code == "B1K" and index == 0 else f"North{index}"
            if code == "B1K" and index == 6:  # wider than the column of a small phone
                first, last = "Maksymiliana", "Brzęczyszczykiewicz-Konstantynopolitańczykowska"
            country = "" if code == "B1K" and index == 2 else "PL"
            entry = database.insert_player(
                tournament_id, f"{first} {last}", sight, country,
                first_name=first, last_name=last, gender=gender,
            )
            player = next(item for item in database.fetch_players(tournament_id) if item["id"] == entry)
            gid = player["global_player_id"]
            if code == "B1K" and index == 1:
                hidden_id = gid
            place = 1 if index == 0 else (2 if index in (1, 2) else index + 1)
            previous = None if code == "B1K" and index == 4 else place
            season_2025 = None if code == "B1K" and index == 3 else 4
            rows.append({
                "global_player_id": gid,
                "place": place,
                "previous_place": previous,
                "points": 40 - index,
                "season_points": {"2026": 20 - index, "2025": season_2025},
                "tournaments_counted": 2,
                "tournaments_played": 3,
                "best_place": place,
                "results": [{
                    "tournament_id": tournament_id,
                    "name": "North Open",
                    "date": "2026-06-02",
                    "place": place,
                    "points": 10,
                    "counted": True,
                }],
            })
        payload_categories.append({
            "code": code, "sight_class": sight, "gender": gender, "rows": rows,
        })
    if hidden_id:
        empty = {"birth_date": False, "photo": False, "country": False, "profile_hidden": False}
        with database.db_conn() as conn:
            store_flags(conn.cursor(), hidden_id, {**empty, "profile_hidden": True})
            conn.commit()
    insert_published_ranking(
        series_id,
        "2026-12-01",
        {"format_version": 1, "seasons": [2026, 2025], "categories": payload_categories},
        is_sample=True,
    )


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    tmp = Path(tempfile.mkdtemp(prefix="series-host-e2e-"))
    db_path = tmp / "e2e.sqlite3"
    os.environ["DATABASE_PATH"] = str(db_path)
    os.environ.setdefault("SECRET_KEY", "series-host-e2e-secret")

    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host
    from wyniki.services.series_brand import apply
    from wyniki.services.uploaded_pictures import store

    database.init_db()
    north = series_db.create_series("North Tour", slug="north-tour")
    set_series_host(north, "tour.example")
    apply(north, {
        "short_name": "North",
        "tagline": "Live scores of the North Tour",
        "color_light": "#0a5fd0",
        "color_dark": "#9ad1ff",
        "color_header": "#1b2430",
    })
    logo = _logo_png()
    series_db.set_logo(north, store("series-logos", "north-tour", logo, ".png"))
    series_db.set_logo(north, store("series-logos", "north-tour-dark", logo, ".png"), "logo_dark_path")
    tid = database.insert_tournament("North Open", "2026-06-01", "2026-06-02", active=True, city="North")
    series_db.attach_tournament(north, tid)
    _publish_sample_ranking(database, north, tid)

    from app import create_app

    app = create_app()
    app.run(host="127.0.0.1", port=PORT, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
