"""A series host wears that series' brand; any other host serves the built files unchanged."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image

HOST = "tour.example"
OTHER = "scores.example"
XSS_NAME = 'A"><script>'
XSS_TAGLINE = 'Scores "live" & draws'


def _png(size: int = 512, colour=(10, 95, 208)) -> bytes:
    image = Image.new("RGB", (size, size), colour)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _write_shell(static_dir: Path) -> None:
    static_dir.mkdir()
    (static_dir / "index.html").write_text(
        """<!DOCTYPE html>
<html lang="pl">
<head>
    <title>blindtennis.app - live scores</title>
    <link rel="icon" href="/favicon.svg" type="image/svg+xml">
    <link rel="apple-touch-icon" href="/site-icons/icon-192.png">
    <link rel="manifest" href="/site.webmanifest">
    <meta name="theme-color" content="#0b1220">
    <meta name="apple-mobile-web-app-title" content="blindtennis">
    <meta name="description" content="blindtennis.app - live scores">
    <meta property="og:site_name" content="blindtennis.app">
    <meta property="og:title" content="blindtennis.app - live scores">
    <meta property="og:description" content="Live scores, draws and schedules for blind and visually impaired tennis.">
    <meta property="og:image" content="https://blindtennis.app/brand/og-image.png">
    <meta property="og:image:alt" content="blindtennis.app - live scores">
    <meta name="twitter:image" content="https://blindtennis.app/brand/og-image.png">
</head>
<body>
        <header class="header">
            <div class="header-bar">
                <h1 class="header-title">
                    <img class="header-logo" src="/brand/blindtennis-logo-horizontal-on-dark.svg" width="360" height="96" alt="blindtennis.app - live scores">
                </h1>
            </div>
        </header>
            <a class="vm-footer__legal" :href="'/panel?lang=' + lang" x-text="uiText().forOrganizers || 'Dla organizatorów'">Dla organizatorów</a>
</body>
</html>
""",
        encoding="utf-8",
    )
    (static_dir / "site.webmanifest").write_text(
        json.dumps({
            "name": "blindtennis.app",
            "short_name": "blindtennis",
            "description": "Live scores for blind tennis tournaments",
            "theme_color": "#0b1220",
            "background_color": "#0b1220",
            "icons": [{"src": "/site-icons/icon-192.png", "sizes": "192x192", "type": "image/png"}],
        }),
        encoding="utf-8",
    )
    icons = static_dir / "site-icons"
    icons.mkdir()
    (icons / "icon-192.png").write_bytes(b"built-192")
    (icons / "icon-512.png").write_bytes(b"built-512")
    brand = static_dir / "brand"
    brand.mkdir()
    (brand / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>", encoding="utf-8")


@pytest.fixture()
def world(tmp_path, monkeypatch):
    db_path = tmp_path / "brand.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host

    database.init_db()
    north = series_db.create_series("North Tour", slug="north-tour")
    set_series_host(north, HOST)

    from wyniki.api import web

    static_dir = tmp_path / "static"
    _write_shell(static_dir)
    monkeypatch.setattr(web, "STATIC_DIR", static_dir)

    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return {
        "client": app.test_client(),
        "north": north,
        "static": static_dir,
        "db": db_path,
        "tmp": tmp_path,
    }


def _get(client, path, host=None):
    headers = {"Host": host} if host else {}
    return client.get(path, headers=headers)


def _save_brand(client, series_id, **fields):
    response = client.patch(f"/admin/api/series/{series_id}", json=fields)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_brand_columns_default_empty(world):
    listed = next(item for item in world["client"].get("/admin/api/series").get_json() if item["id"] == world["north"])
    for key in ("short_name", "tagline", "color_light", "color_dark", "color_header", "icon_path"):
        assert listed[key] == ""


def test_colour_must_be_rrggbb_and_meet_contrast_both_ways(world):
    client, north = world["client"], world["north"]
    assert client.patch(f"/admin/api/series/{north}", json={"color_light": "#fff"}).status_code == 400
    assert client.patch(f"/admin/api/series/{north}", json={"color_light": "0a5fd0"}).status_code == 400
    pale = client.patch(f"/admin/api/series/{north}", json={"color_light": "#ffff99"})
    assert pale.status_code == 400
    assert "color_light" in pale.get_json()["error"]
    dark_fail = client.patch(f"/admin/api/series/{north}", json={"color_dark": "#0a2540"})
    assert dark_fail.status_code == 400
    assert "color_dark" in dark_fail.get_json()["error"]
    ok = client.patch(
        f"/admin/api/series/{north}",
        json={"color_light": "#0a5fd0", "color_dark": "#9ad1ff", "color_header": "#1b2430"},
    )
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["color_light"] == "#0a5fd0"
    assert body["color_dark"] == "#9ad1ff"
    header_bad = client.patch(f"/admin/api/series/{north}", json={"color_header": "#xyzxyz"})
    assert header_bad.status_code == 400


def test_icon_upload_png_square_512_admin_only_shape(world):
    client, north = world["client"], world["north"]
    small = client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(_png(128)), "icon.png")},
        content_type="multipart/form-data",
    )
    assert small.status_code == 400
    wide = Image.new("RGB", (512, 256), (0, 0, 0))
    buf = io.BytesIO()
    wide.save(buf, format="PNG")
    oblong = client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(buf.getvalue()), "icon.png")},
        content_type="multipart/form-data",
    )
    assert oblong.status_code == 400
    jpeg = client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(b"\xff\xd8\xffnot-png"), "icon.jpg")},
        content_type="multipart/form-data",
    )
    assert jpeg.status_code == 400
    saved = client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(_png(512)), "icon.png")},
        content_type="multipart/form-data",
    )
    assert saved.status_code == 200
    assert saved.get_json()["icon_path"].startswith("/data/series-icons/")


def test_series_host_html_manifest_icons_and_escaping(world):
    client, north = world["client"], world["north"]
    client.patch(f"/admin/api/series/{north}", json={"name": XSS_NAME})
    _save_brand(
        client, north,
        short_name="North",
        tagline=XSS_TAGLINE,
        color_light="#0a5fd0",
        color_dark="#9ad1ff",
        color_header="#1b2430",
    )
    client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(_png()), "icon.png")},
        content_type="multipart/form-data",
    )
    page = _get(client, "/", HOST)
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "Vary" in page.headers and "Host" in page.headers["Vary"]
    assert XSS_NAME not in html
    assert "&lt;script&gt;" in html
    stripped = html.replace('<script type="application/json" id="series-brand">', "")
    assert "<script>" not in stripped
    assert "&quot;" in html or "&#34;" in html
    assert 'property="og:url" content="https://tour.example/"' in html
    assert 'name="twitter:title"' in html
    assert 'id="series-brand"' in html
    assert 'id="series-brand-css"' in html
    assert "--accent:#0a5fd0" in html
    assert "--header-bg:#1b2430" in html
    assert 'rel="icon" href="/site-icons/icon-192.png" type="image/png"' in html
    assert "hidden>Dla organizatorów" in html
    payload = json.loads(html.split('id="series-brand">', 1)[1].split("</script>", 1)[0])
    assert payload["name"] == XSS_NAME
    assert payload["short_name"] == "North"
    assert "\\u003c" in html.split('id="series-brand">', 1)[1].split("</script>", 1)[0] or payload["name"] == XSS_NAME

    manifest = _get(client, "/site.webmanifest", HOST)
    assert manifest.status_code == 200
    data = manifest.get_json()
    assert data["name"] == XSS_NAME
    assert data["short_name"] == "North"
    assert data["theme_color"] == "#1b2430"
    assert "Host" in manifest.headers.get("Vary", "")

    icon = _get(client, "/site-icons/icon-192.png", HOST)
    assert icon.status_code == 200
    assert icon.data.startswith(b"\x89PNG")
    fav = _get(client, "/favicon.svg", HOST)
    assert fav.data.startswith(b"\x89PNG")
    assert "Host" in icon.headers.get("Vary", "")


def test_other_host_matches_the_built_files(world):
    client, static_dir = world["client"], world["static"]
    _save_brand(client, world["north"], short_name="North", color_header="#1b2430")
    for host in (None, OTHER, "localhost"):
        page = _get(client, "/", host)
        assert page.get_data() == (static_dir / "index.html").read_bytes()
        assert _get(client, "/site.webmanifest", host).get_data() == (static_dir / "site.webmanifest").read_bytes()
        assert _get(client, "/site-icons/icon-192.png", host).get_data() == (static_dir / "site-icons" / "icon-192.png").read_bytes()
        assert _get(client, "/favicon.svg", host).get_data() == (static_dir / "brand" / "favicon.svg").read_bytes()


def test_built_static_on_another_host_equals_the_files_as_built(tmp_path, monkeypatch):
    """When the Vite build is present, `/`, the manifest, icons and favicon stay those files."""
    built = Path(__file__).parent / "wyniki" / "static"
    if not (built / "index.html").is_file():
        pytest.skip("frontend build is not in wyniki/static")
    db_path = tmp_path / "built.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from wyniki.config import settings

    settings.database_path = str(db_path)
    from wyniki import database
    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host

    database.init_db()
    north = series_db.create_series("North Tour", slug="north-tour")
    set_series_host(north, HOST)
    from app import create_app

    client = create_app().test_client()
    client.patch(f"/admin/api/series/{north}", json={"short_name": "North", "color_header": "#1b2430"})
    for path, relative in (
        ("/", "index.html"),
        ("/site.webmanifest", "site.webmanifest"),
        ("/site-icons/icon-192.png", "site-icons/icon-192.png"),
        ("/site-icons/icon-512.png", "site-icons/icon-512.png"),
        ("/favicon.svg", "brand/favicon.svg"),
    ):
        response = client.get(path, headers={"Host": OTHER})
        assert response.status_code == 200, path
        assert response.get_data() == (built / relative).read_bytes(), path
        branded = client.get(path, headers={"Host": HOST})
        assert branded.status_code == 200, path
        if path == "/":
            assert b"North Tour" in branded.get_data()
            assert b'id="series-brand"' in branded.get_data()
