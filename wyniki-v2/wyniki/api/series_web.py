"""Serve the public shell of a series host, and leave every other host on the built files."""
from __future__ import annotations

import json
from pathlib import Path

from flask import Response, request, send_from_directory

from ..services.series_page import brand_html, brand_manifest, current_brand, icon_file


def vary_host(response: Response) -> Response:
    existing = response.headers.get("Vary")
    response.headers["Vary"] = "Host" if not existing else f"{existing}, Host"
    return response


def branded_index(static_dir: Path, html: str) -> Response | None:
    """The rewritten page on a series host, or None so the caller serves the built file."""
    brand = current_brand(request.host)
    if brand is None:
        return None
    response = Response(brand_html(html, brand, request.host), mimetype="text/html; charset=utf-8")
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return vary_host(response)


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
