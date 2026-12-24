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

    from app import create_app

    app = create_app()
    app.run(host="127.0.0.1", port=PORT, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
