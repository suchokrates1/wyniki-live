"""The square PNG a series uses as its home-screen icon. Admin only."""
from __future__ import annotations

from collections import Counter
from io import BytesIO
from pathlib import Path

from ..database.series_brand import set_icon_path
from .uploaded_pictures import drop, folder_path, store

FOLDER = "series-icons"
MIN_SIDE = 512
SIZES = (192, 512)
SAFE = 0.8


def _png_bytes(picture) -> bytes:
    buf = BytesIO()
    picture.save(buf, format="PNG")
    return buf.getvalue()


def _edge_colour(picture) -> tuple[int, int, int]:
    rgba = picture.convert("RGBA")
    width, height = rgba.size
    edge = []
    for x in range(width):
        edge.append(rgba.getpixel((x, 0))[:3])
        edge.append(rgba.getpixel((x, height - 1))[:3])
    for y in range(height):
        edge.append(rgba.getpixel((0, y))[:3])
        edge.append(rgba.getpixel((width - 1, y))[:3])
    return Counter(edge).most_common(1)[0][0]


def _resized(picture, size: int):
    from PIL import Image

    return picture.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def _maskable(picture, size: int):
    from PIL import Image

    canvas = Image.new("RGBA", (size, size), _edge_colour(picture) + (255,))
    inner = max(1, int(size * SAFE))
    scaled = _resized(picture, inner)
    offset = (size - inner) // 2
    canvas.paste(scaled, (offset, offset), scaled)
    return canvas


def derived_paths(icon_path: str) -> list[Path]:
    """The 192, 512 and maskable files that belong to one stored icon."""
    if not icon_path:
        return []
    stem = Path(icon_path).stem
    folder = folder_path(FOLDER)
    names = [f"{stem}-{size}.png" for size in SIZES]
    names += [f"{stem}-{size}-maskable.png" for size in SIZES]
    return [folder / name for name in names]


def _write_sizes(icon_path: str, picture) -> None:
    for path in derived_paths(icon_path):
        # The end of the name only: the random part before it can hold "512" too.
        size = 512 if path.stem.removesuffix("-maskable").endswith("-512") else 192
        image = _maskable(picture, size) if path.name.endswith("-maskable.png") else _resized(picture, size)
        path.write_bytes(_png_bytes(image))


def drop_icon(icon_path: str) -> None:
    """Deletes the stored icon and every size made from it."""
    drop(FOLDER, icon_path)
    for path in derived_paths(icon_path):
        path.unlink(missing_ok=True)


def save(series_id: int, slug: str, uploaded_file) -> tuple[dict, int]:
    """PNG, square, at least 512×512. Writes 192 and 512 copies. The previous icon goes."""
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
    _write_sizes(path, picture)
    drop_icon(set_icon_path(series_id, path))
    return {"icon_path": path}, 200


def remove(series_id: int) -> dict:
    drop_icon(set_icon_path(series_id, ""))
    return {"icon_path": ""}


def served_file(icon_path: str, filename: str) -> Path | None:
    """The derived PNG for a public icon URL, or None when this series has no icon."""
    if not icon_path:
        return None
    stem = Path(icon_path).stem
    folder = folder_path(FOLDER)
    mapping = {
        "icon-192.png": f"{stem}-192.png",
        "icon-512.png": f"{stem}-512.png",
        "icon-192-maskable.png": f"{stem}-192-maskable.png",
        "icon-512-maskable.png": f"{stem}-512-maskable.png",
        "favicon.svg": f"{stem}-192.png",
    }
    name = mapping.get(filename)
    if not name:
        return None
    path = folder / name
    return path if path.is_file() else None
