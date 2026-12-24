"""Public HTML, manifest and icons of a series host. Other hosts keep the built files.

Every series value that lands in HTML is escaped for the place it sits: attributes,
text, JSON. Replacements are functions, so a backslash in a name cannot become a
regex group. Colours that reach a style block have already been checked as #rrggbb.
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
from .series_icon import served_file

DEFAULT_NAME = "blindtennis.app"
DEFAULT_SHORT = "blindtennis"
DEFAULT_TITLE = "blindtennis.app - live scores"
DEFAULT_DESCRIPTION = "Live scores, draws and schedules for blind and visually impaired tennis."
DEFAULT_THEME = "#0b1220"
HEADER_LOGO = re.compile(
    r'<img class="header-logo" src="/brand/blindtennis-logo-horizontal-on-dark\.svg"[^>]*>'
)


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
    escaped = _attr(value)

    def first(match: re.Match[str]) -> str:
        return match.group(1) + escaped + match.group(2)

    pattern = rf'(<meta\s+[^>]*{attr}="{re.escape(key)}"[^>]*content=")[^"]*(")'
    updated, n = re.subn(pattern, first, html_text, count=1)
    if n:
        return updated
    pattern = rf'(<meta\s+[^>]*content=")[^"]*("[^>]*{attr}="{re.escape(key)}")'
    updated, n = re.subn(pattern, first, html_text, count=1)
    return updated if n else html_text


def _drop_meta(html_text: str, attr: str, key: str) -> str:
    return re.sub(rf'\s*<meta\s+[^>]*{attr}="{re.escape(key)}"[^>]*>', "", html_text, count=1)


def _header_markup(brand: dict[str, Any]) -> str:
    name = str(brand.get("name") or "")
    logo = _logo_for_header(brand)
    if logo:
        return f'<img class="header-logo" src="{_attr(logo)}" alt="{_attr(name)}">'
    return f'<span class="header-name">{_text(name)}</span>'


def _inject_brand(html_text: str, brand: dict[str, Any], extra: str = "") -> str:
    css = css_block(brand)
    inject = extra
    if css:
        inject += f'<style id="series-brand-css">{css}</style>\n'
    inject += f'<script type="application/json" id="series-brand">{_json(public_payload(brand))}</script>\n'
    return html_text.replace("</head>", f"{inject}</head>", 1)


def _paint_header(html_text: str, brand: dict[str, Any]) -> str:
    return HEADER_LOGO.sub(lambda _: _header_markup(brand), html_text, count=1)


def brand_html(html_text: str, brand: dict[str, Any], request_host: str) -> str:
    """Rewrite the public page for this series. Inserted values cannot leave their slot."""
    origin = _origin(request_host)
    name = str(brand.get("name") or DEFAULT_NAME)
    title = _title(brand)
    tagline = _tagline(brand)
    short = _short(brand)
    theme = str(brand.get("color_header") or "") or DEFAULT_THEME
    icon = brand.get("icon_path") or ""

    html_text = re.sub(r"<title>[^<]*</title>", lambda _: f"<title>{_text(title)}</title>", html_text, count=1)
    html_text = _replace_meta(html_text, "name", "description", tagline)
    html_text = _replace_meta(html_text, "name", "theme-color", theme)
    html_text = _replace_meta(html_text, "name", "apple-mobile-web-app-title", short)
    html_text = _replace_meta(html_text, "property", "og:site_name", name)
    html_text = _replace_meta(html_text, "property", "og:title", title)
    html_text = _replace_meta(html_text, "property", "og:description", tagline)
    html_text = _replace_meta(html_text, "property", "og:image:alt", title)

    if icon:
        image = f"{origin}/site-icons/icon-512.png"
        html_text = _replace_meta(html_text, "property", "og:image", image)
        html_text = _replace_meta(html_text, "property", "og:image:width", "512")
        html_text = _replace_meta(html_text, "property", "og:image:height", "512")
        html_text = _replace_meta(html_text, "name", "twitter:card", "summary")
        html_text = _replace_meta(html_text, "name", "twitter:image", image)
        html_text = re.sub(
            r'<link rel="icon" href="/favicon\.svg" type="image/svg\+xml">',
            lambda _: f'<link rel="icon" href="{_attr(_icon_href(brand))}" type="image/png">',
            html_text,
            count=1,
        )
    else:
        for attr, key in (
            ("property", "og:image"),
            ("property", "og:image:type"),
            ("property", "og:image:width"),
            ("property", "og:image:height"),
            ("property", "og:image:alt"),
            ("name", "twitter:image"),
        ):
            html_text = _drop_meta(html_text, attr, key)

    html_text = _paint_header(html_text, brand)
    html_text = html_text.replace(
        'x-text="uiText().forOrganizers || \'Dla organizatorów\'">Dla organizatorów</a>',
        'x-text="uiText().forOrganizers || \'Dla organizatorów\'" hidden>Dla organizatorów</a>',
        1,
    )
    extra = (
        f'<meta property="og:url" content="{_attr(origin + "/")}">\n'
        f'<meta name="twitter:title" content="{_attr(title)}">\n'
        f'<meta name="twitter:description" content="{_attr(tagline)}">\n'
    )
    return _inject_brand(html_text, brand, extra)


def brand_privacy(html_text: str, brand: dict[str, Any]) -> str:
    """Series header and colours on the privacy page. The policy text stays as built."""
    return _inject_brand(_paint_header(html_text, brand), brand)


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
            {"src": "/site-icons/icon-192-maskable.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "/site-icons/icon-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ]
    return manifest


def icon_file(brand: dict[str, Any] | None, static_dir: Path, filename: str) -> Path | None:
    """The series PNG of the requested size when set, else None so the caller serves today's file."""
    if not brand or not brand.get("icon_path"):
        return None
    return served_file(str(brand["icon_path"]), filename)
