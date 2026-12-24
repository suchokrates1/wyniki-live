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
    <meta property="og:image:type" content="image/png">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta property="og:image:alt" content="blindtennis.app - live scores">
    <meta name="twitter:card" content="summary_large_image">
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
    (static_dir / "privacy.html").write_text(
        """<!DOCTYPE html>
<html lang="pl">
<head>
    <title>Polityka prywatności — blindtennis.app</title>
    <link rel="icon" href="/favicon.svg" type="image/svg+xml">
</head>
<body>
        <header class="header">
            <div class="header-bar">
                <h1 class="header-title">
                    <a href="/" class="privacy-brand">
                        <img class="header-logo" src="/brand/blindtennis-logo-horizontal-on-dark.svg" width="360" height="96" alt="blindtennis.app - live scores">
                    </a>
                </h1>
            </div>
        </header>
        <p class="privacy-intro">Ten dokument opisuje, jak Vest Media przetwarza dane osobowe w serwisie blindtennis.app.</p>
</body>
</html>
""",
        encoding="utf-8",
    )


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
    response = client.get(path, headers=headers)
    response.get_data()
    response.close()  # Windows cannot delete a file a response still holds open
    return response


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


REGEX_NAME = r"A\1 \g<0> \d\\"
REGEX_TAGLINE = r"B\1 \g<9> \d\\"


def test_regex_replacement_text_does_not_take_the_series_host_down(world):
    client, north = world["client"], world["north"]
    saved = client.patch(
        f"/admin/api/series/{north}",
        json={"name": REGEX_NAME, "tagline": REGEX_TAGLINE},
    )
    assert saved.status_code == 200, saved.get_json()
    page = _get(client, "/", HOST)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert r"A\1" in html
    assert r"\g&lt;0&gt;" in html
    assert r"\d" in html
    assert r"B\1" in html
    assert r"\g&lt;9&gt;" in html
    assert html.rstrip().endswith("</html>")


def test_refused_patch_leaves_the_row_unchanged(world):
    client, north = world["client"], world["north"]
    before = client.get("/admin/api/series").get_json()
    row = next(item for item in before if item["id"] == north)
    refused = client.patch(
        f"/admin/api/series/{north}",
        json={"host": "other.example", "color_light": "#ffff99", "name": "Changed"},
    )
    assert refused.status_code == 400
    after = next(item for item in client.get("/admin/api/series").get_json() if item["id"] == north)
    assert after["host"] == row["host"]
    assert after["name"] == row["name"]
    assert after["color_light"] == row["color_light"]

    from wyniki.database import series as series_db
    from wyniki.database.series_host import set_series_host

    other = series_db.create_series("South Tour", slug="south-tour")
    set_series_host(other, "south.example")
    taken = client.patch(
        f"/admin/api/series/{north}",
        json={"host": "south.example", "short_name": "Nope"},
    )
    assert taken.status_code == 409
    again = next(item for item in client.get("/admin/api/series").get_json() if item["id"] == north)
    assert again["host"] == row["host"]
    assert again["short_name"] == row["short_name"]


def test_brand_css_keeps_each_theme_on_its_own_accent(world):
    from wyniki.services.series_colour import css_block

    light_only = css_block({"color_light": "#0a5fd0", "color_dark": "", "color_header": ""})
    assert "--accent:#0a5fd0" in light_only
    assert '[data-theme="dark"]' in light_only
    assert "--accent:#9ad1ff" in light_only
    dark_only = css_block({"color_light": "", "color_dark": "#9ad1ff", "color_header": ""})
    assert "--accent:#9ad1ff" in dark_only
    assert ":root{--accent:#9ad1ff" not in dark_only.replace(" ", "")
    header_only = css_block({"color_light": "", "color_dark": "", "color_header": "#1b2430"})
    assert "--header-bg:#1b2430" in header_only
    assert "--accent:#0a5fd0" not in header_only
    assert "--accent:#9ad1ff" not in header_only

    client, north = world["client"], world["north"]
    _save_brand(client, north, color_light="#0a5fd0")
    html = _get(client, "/", HOST).get_data(as_text=True)
    assert '[data-theme="dark"]' in html
    assert "--accent:#9ad1ff" in html


def test_uploaded_icon_is_served_at_the_declared_sizes(world):
    client, north = world["client"], world["north"]
    saved = client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(_png(1024, (200, 40, 40))), "icon.png")},
        content_type="multipart/form-data",
    )
    assert saved.status_code == 200
    icon_path = saved.get_json()["icon_path"]
    for path, side in (("/site-icons/icon-192.png", 192), ("/site-icons/icon-512.png", 512)):
        response = _get(client, path, HOST)
        assert response.status_code == 200
        picture = Image.open(io.BytesIO(response.data))
        assert picture.size == (side, side)
    maskable = _get(client, "/site-icons/icon-512-maskable.png", HOST)
    assert maskable.status_code == 200
    padded = Image.open(io.BytesIO(maskable.data))
    assert padded.size == (512, 512)
    assert padded.getpixel((0, 0))[:3] == padded.getpixel((8, 8))[:3]
    manifest = _get(client, "/site.webmanifest", HOST).get_json()
    purposes = {(item["sizes"], item["purpose"], item["src"]) for item in manifest["icons"]}
    assert ("192x192", "any", "/site-icons/icon-192.png") in purposes
    assert ("512x512", "maskable", "/site-icons/icon-512-maskable.png") in purposes

    removed = client.delete(f"/admin/api/series/{north}/icon")
    assert removed.status_code == 200
    folder = world["tmp"] / "series-icons"
    leftover = list(folder.glob("*")) if folder.exists() else []
    assert leftover == []
    assert icon_path


def test_icon_sizes_ignore_512_in_the_stored_name(tmp_path, monkeypatch):
    from wyniki.services import series_icon

    monkeypatch.setattr(series_icon, "folder_path", lambda folder: tmp_path)
    stored = "/data/series-icons/tour-icon-7b512e09.png"
    series_icon._write_sizes(stored, Image.open(io.BytesIO(_png(512))))
    sizes = {path.name: Image.open(path).size[0] for path in series_icon.derived_paths(stored)}
    assert sizes == {
        "tour-icon-7b512e09-192.png": 192,
        "tour-icon-7b512e09-512.png": 512,
        "tour-icon-7b512e09-192-maskable.png": 192,
        "tour-icon-7b512e09-512-maskable.png": 512,
    }


def test_link_preview_uses_the_series_icon_or_no_picture(world):
    client, north = world["client"], world["north"]
    bare = _get(client, "/", HOST).get_data(as_text=True)
    assert "og:image" not in bare
    assert "twitter:image" not in bare
    assert "blindtennis.app/brand/og-image.png" not in bare

    client.post(
        f"/admin/api/series/{north}/icon",
        data={"icon": (io.BytesIO(_png()), "icon.png")},
        content_type="multipart/form-data",
    )
    html = _get(client, "/", HOST).get_data(as_text=True)
    assert 'property="og:image" content="https://tour.example/site-icons/icon-512.png"' in html
    assert 'property="og:image:width" content="512"' in html
    assert 'property="og:image:height" content="512"' in html
    assert 'name="twitter:card" content="summary"' in html
    assert 'name="twitter:image" content="https://tour.example/site-icons/icon-512.png"' in html
    assert "1200" not in html
    assert "summary_large_image" not in html


def test_header_focus_uses_header_ink_when_the_header_colour_is_set(world):
    client, north = world["client"], world["north"]
    _save_brand(client, north, color_header="#1b2430")
    html = _get(client, "/", HOST).get_data(as_text=True)
    assert ".header{--focus:var(--header-fg);}" in html.replace(" ", "")
    assert ".push-panel{--focus:var(--accent);}" in html.replace(" ", "")
    other = _get(client, "/", OTHER).get_data(as_text=True)
    assert "--focus:var(--header-fg)" not in other


def test_accent_must_contrast_with_its_wash(world):
    client, north = world["client"], world["north"]
    light = client.patch(f"/admin/api/series/{north}", json={"color_light": "#0055f5"})
    assert light.status_code == 400
    assert "wash" in light.get_json()["error"]
    dark = client.patch(f"/admin/api/series/{north}", json={"color_dark": "#5078f8"})
    assert dark.status_code == 400
    assert "wash" in dark.get_json()["error"]
    listed = next(item for item in client.get("/admin/api/series").get_json() if item["id"] == north)
    assert listed["color_light"] == ""
    assert listed["color_dark"] == ""


def test_series_host_headers_name_vary_and_charset_once(world):
    page = _get(world["client"], "/", HOST)
    vary = [part.strip() for part in page.headers.get("Vary", "").split(",") if part.strip()]
    assert vary.count("Host") == 1
    content_type = page.headers.get("Content-Type", "")
    assert content_type.lower().count("charset") == 1
    other = _get(world["client"], "/", OTHER)
    other_vary = [part.strip() for part in other.headers.get("Vary", "").split(",") if part.strip()]
    assert other_vary.count("Host") == 1


def test_privacy_on_a_series_host_wears_the_series_header(world):
    client, north = world["client"], world["north"]
    _save_brand(client, north, color_header="#1b2430", color_light="#0a5fd0")
    page = _get(client, "/privacy", HOST)
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "blindtennis-logo-horizontal-on-dark.svg" not in html
    assert "North Tour" in html
    assert "--header-bg:#1b2430" in html
    assert "Ten dokument opisuje, jak Vest Media przetwarza dane osobowe w serwisie blindtennis.app." in html
    other = _get(client, "/privacy", OTHER)
    assert other.get_data() == (world["static"] / "privacy.html").read_bytes()
