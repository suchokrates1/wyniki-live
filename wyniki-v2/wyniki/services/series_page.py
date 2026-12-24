"""Public HTML, manifest and icons of a series host. Other hosts keep the built files.

Every series value that lands in HTML is escaped for the place it sits: attributes,
text, JSON. Colours that reach a style block have already been checked as #rrggbb.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any

from ..database.series_brand import brand_of
from ..database.series_host import host_without_port, series_id_for_host
from .series_colour import css_block, header_vars, text_on

DEFAULT_NAME = "blindtennis.app"
DEFAULT_SHORT = "blindtennis"
DEFAULT_TITLE = "blindtennis.app - live scores"
DEFAULT_DESCRIPTION = "Live scores, draws and schedules for blind and visually impaired tennis."
DEFAULT_THEME = "#0b1220"


def current_brand(request_host: str) -> dict[str, Any] | None:
    """The series of this host, with brand fields, or None on any other host."""
    series_id = series_id_for_host(host_without_port(request_host))
    if series_id is None:
        return None
    return brand_of(series_id)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def _text(value: str) -> str:
    return html.escape(value, quote=False)


def _json(payload: dict[str, Any]) -> str:
    dumped = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
    return dumped.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _origin(host: str) -> str:
    return f"https://{host_without_port(host)}"


def _short(brand: dict[str, Any]) -> str:
    return str(brand.get("short_name") or "").strip() or str(brand.get("name") or DEFAULT_SHORT)


def _tagline(brand: dict[str, Any]) -> str:
    return str(brand.get("tagline") or "").strip() or DEFAULT_DESCRIPTION


def _title(brand: dict[str, Any]) -> str:
    name = str(brand.get("name") or DEFAULT_NAME)
    tagline = str(brand.get("tagline") or "").strip()
    return f"{name} - {tagline}" if tagline else f"{name} - live scores"


def _icon_href(brand: dict[str, Any]) -> str:
    return "/site-icons/icon-192.png" if brand.get("icon_path") else "/favicon.svg"


def _logo_for_header(brand: dict[str, Any]) -> str:
    header = str(brand.get("color_header") or "")
    dark_header = True if not header else text_on(header) == "#ffffff"
    light = str(brand.get("logo_path") or "")
    night = str(brand.get("logo_dark_path") or "")
    if dark_header:
        return night or light
    return light or night


def public_payload(brand: dict[str, Any]) -> dict[str, Any]:
    """What the frontend reads: names, logos, colours. Paths stay on this origin."""
    header = str(brand.get("color_header") or "")
    return {
        "id": int(brand.get("id") or 0),
        "name": str(brand.get("name") or ""),
        "short_name": _short(brand),
        "tagline": str(brand.get("tagline") or ""),
        "logo_path": str(brand.get("logo_path") or ""),
        "logo_dark_path": str(brand.get("logo_dark_path") or ""),
        "header_logo": _logo_for_header(brand),
        "icon_path": str(brand.get("icon_path") or ""),
        "color_light": str(brand.get("color_light") or ""),
        "color_dark": str(brand.get("color_dark") or ""),
        "color_header": header,
        "header_fg": header_vars(header).get("--header-fg", ""),
    }


def _replace_meta(html_text: str, attr: str, key: str, value: str) -> str:
    pattern = rf'(<meta\s+[^>]*{attr}="{re.escape(key)}"[^>]*content=")[^"]*(")'
    updated, n = re.subn(pattern, rf"\g<1>{_attr(value)}\2", html_text, count=1)
    if n:
        return updated
    pattern = rf'(<meta\s+[^>]*content=")[^"]*("[^>]*{attr}="{re.escape(key)}")'
    updated, n = re.subn(pattern, rf"\g<1>{_attr(value)}\2", html_text, count=1)
    return updated if n else html_text


def _header_markup(brand: dict[str, Any]) -> str:
    name = str(brand.get("name") or "")
    logo = _logo_for_header(brand)
    if logo:
        return (
            f'<img class="header-logo" src="{_attr(logo)}" alt="{_attr(name)}">'
        )
    return f'<span class="header-name">{_text(name)}</span>'


def brand_html(html_text: str, brand: dict[str, Any], request_host: str) -> str:
    """Rewrite the public page for this series. Inserted values cannot leave their slot."""
    origin = _origin(request_host)
    name = str(brand.get("name") or DEFAULT_NAME)
    title = _title(brand)
    tagline = _tagline(brand)
    short = _short(brand)
    theme = str(brand.get("color_header") or "") or DEFAULT_THEME
    icon = brand.get("icon_path") or ""
    image = f"{origin}{icon}" if icon else f"{origin}/brand/og-image.png"

    html_text = re.sub(r"<title>[^<]*</title>", f"<title>{_text(title)}</title>", html_text, count=1)
    html_text = _replace_meta(html_text, "name", "description", tagline)
    html_text = _replace_meta(html_text, "name", "theme-color", theme)
    html_text = _replace_meta(html_text, "name", "apple-mobile-web-app-title", short)
    html_text = _replace_meta(html_text, "property", "og:site_name", name)
    html_text = _replace_meta(html_text, "property", "og:title", title)
    html_text = _replace_meta(html_text, "property", "og:description", tagline)
    html_text = _replace_meta(html_text, "property", "og:image", image)
    html_text = _replace_meta(html_text, "property", "og:image:alt", title)
    html_text = _replace_meta(html_text, "name", "twitter:image", image)

    if icon:
        html_text = re.sub(
            r'<link rel="icon" href="/favicon\.svg" type="image/svg\+xml">',
            f'<link rel="icon" href="{_attr(_icon_href(brand))}" type="image/png">',
            html_text,
            count=1,
        )
        html_text = re.sub(
            r'<link rel="apple-touch-icon" href="/site-icons/icon-192\.png">',
            '<link rel="apple-touch-icon" href="/site-icons/icon-192.png">',
            html_text,
            count=1,
        )

    html_text = re.sub(
        r'<img class="header-logo" src="/brand/blindtennis-logo-horizontal-on-dark\.svg"[^>]*>',
        _header_markup(brand),
        html_text,
        count=1,
    )
    html_text = html_text.replace(
        'x-text="uiText().forOrganizers || \'Dla organizatorów\'">Dla organizatorów</a>',
        'x-text="uiText().forOrganizers || \'Dla organizatorów\'" hidden>Dla organizatorów</a>',
        1,
    )

    css = css_block(brand)
    payload = public_payload(brand)
    inject = ""
    if css:
        inject += f'<style id="series-brand-css">{css}</style>\n'
    inject += f'<script type="application/json" id="series-brand">{_json(payload)}</script>\n'
    og_url = f'<meta property="og:url" content="{_attr(origin + "/")}">\n'
    twitter_title = f'<meta name="twitter:title" content="{_attr(title)}">\n'
    twitter_desc = f'<meta name="twitter:description" content="{_attr(tagline)}">\n'
    html_text = html_text.replace("</head>", f"{og_url}{twitter_title}{twitter_desc}{inject}</head>", 1)
    return html_text


def brand_manifest(built: dict[str, Any], brand: dict[str, Any]) -> dict[str, Any]:
    """The series manifest: names, colours and icons. Other keys stay as built."""
    manifest = dict(built)
    manifest["name"] = str(brand.get("name") or built.get("name") or DEFAULT_NAME)
    manifest["short_name"] = _short(brand)
    manifest["description"] = _tagline(brand)
    header = str(brand.get("color_header") or "")
    if header:
        manifest["theme_color"] = header
        manifest["background_color"] = header
    if brand.get("icon_path"):
        manifest["icons"] = [
            {"src": "/site-icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/site-icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/site-icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "/site-icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]
    return manifest


def icon_file(brand: dict[str, Any] | None, static_dir: Path, filename: str) -> Path | None:
    """The series PNG when set, else None so the caller serves today's file."""
    if not brand or not brand.get("icon_path"):
        return None
    from ..config import settings

    name = Path(str(brand["icon_path"])).name
    path = Path(settings.database_path).parent / "series-icons" / name
    return path if path.is_file() else None
