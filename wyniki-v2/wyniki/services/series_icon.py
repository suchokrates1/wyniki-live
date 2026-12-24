"""The square PNG a series uses as its home-screen icon. Admin only."""
from __future__ import annotations

from io import BytesIO

from ..database.series_brand import set_icon_path
from .uploaded_pictures import drop, store

FOLDER = "series-icons"
MIN_SIDE = 512


def save(series_id: int, slug: str, uploaded_file) -> tuple[dict, int]:
    """PNG, square, at least 512×512. The previous icon goes."""
    if not uploaded_file or not uploaded_file.filename:
        return {"error": "No file"}, 400
    name = str(uploaded_file.filename).lower()
    data = uploaded_file.read(2 * 1024 * 1024 + 1)
    if not name.endswith(".png") or not data.startswith(b"\x89PNG"):
        return {"error": "PNG only"}, 400
    if len(data) > 2 * 1024 * 1024:
        return {"error": "File too large", "max_bytes": 2 * 1024 * 1024}, 413
    try:
        from PIL import Image

        picture = Image.open(BytesIO(data))
        picture.load()
    except Exception:
        return {"error": "PNG only"}, 400
    width, height = picture.size
    if width != height:
        return {"error": "Icon must be square"}, 400
    if width < MIN_SIDE:
        return {"error": "Icon must be at least 512x512"}, 400
    path = store(FOLDER, f"{slug or 'series'}-icon", data, ".png")
    drop(FOLDER, set_icon_path(series_id, path))
    return {"icon_path": path}, 200


def remove(series_id: int) -> dict:
    drop(FOLDER, set_icon_path(series_id, ""))
    return {"icon_path": ""}
