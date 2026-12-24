"""Serve the public shell of a series host, and leave every other host on the built files."""
from __future__ import annotations

import json
from pathlib import Path

from flask import Response, request, send_from_directory

from ..services.series_page import brand_html, brand_manifest, brand_privacy, current_brand, icon_file


def vary_host(response: Response) -> Response:
    parts = [part.strip() for part in (response.headers.get("Vary") or "").split(",") if part.strip()]
    if not any(part.lower() == "host" for part in parts):
        parts.append("Host")
    response.headers["Vary"] = ", ".join(parts)
    return response


def _html(body: str) -> Response:
    response = Response(body)
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return vary_host(response)


def branded_index(static_dir: Path, html: str) -> Response | None:
    """The rewritten page on a series host, or None so the caller serves the built file."""
    brand = current_brand(request.host)
    if brand is None:
        return None
    return _html(brand_html(html, brand, request.host))


def branded_privacy(html: str) -> Response | None:
    """The privacy page with the series header and colours, or None on any other host."""
    brand = current_brand(request.host)
    if brand is None:
        return None
    return _html(brand_privacy(html, brand))


def branded_manifest(static_dir: Path) -> Response | None:
    brand = current_brand(request.host)
    if brand is None:
        return None
    built = json.loads((static_dir / "site.webmanifest").read_text(encoding="utf-8"))
    body = json.dumps(brand_manifest(built, brand), ensure_ascii=True, indent=2) + "\n"
    response = Response(body, mimetype="application/manifest+json")
    response.headers["Cache-Control"] = "no-cache"
    return vary_host(response)


def branded_icon(static_dir: Path, filename: str, fallback) -> Response:
    """Series PNG for site-icons and favicon when the series has an icon; otherwise fallback()."""
    brand = current_brand(request.host)
    path = icon_file(brand, static_dir, filename)
    if path is None:
        return vary_host(fallback())
    response = send_from_directory(path.parent, path.name, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=300, must-revalidate"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return vary_host(response)
