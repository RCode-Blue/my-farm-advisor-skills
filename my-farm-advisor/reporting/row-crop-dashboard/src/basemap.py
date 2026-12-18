"""Build-time satellite basemap for the field and soil-type maps.

The dashboard itself stays offline: this module fetches a small mosaic of
imagery tiles while the dashboard is being built, stitches them into a single
JPEG, and returns it as a data URI. The template embeds that image behind the
field polygons and the SSURGO soil-type polygons.

Tiles are cached under ``$XDG_CACHE_HOME/row-crop-dashboard/basemap/tiles``
(default ``~/.cache``). If the network or Pillow is unavailable the build
continues without a backdrop, so the dashboard never depends on this step.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

TILE_SIZE = 256
MAX_TILES = 25
MAX_PIXELS = 1280
PADDING_FRACTION = 0.5

ESRI_TILE_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
ESRI_ATTRIBUTION = "Imagery © Esri, Maxar, Earthstar Geographics"
OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_ATTRIBUTION = "© OpenStreetMap contributors"


def _cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "row-crop-dashboard" / "basemap" / "tiles"


def _walk_coords(node, xs, ys):
    if isinstance(node, (list, tuple)):
        if (
            len(node) >= 2
            and isinstance(node[0], (int, float))
            and isinstance(node[1], (int, float))
            and not isinstance(node[0], bool)
            and not isinstance(node[1], bool)
        ):
            if -180.0 <= node[0] <= 180.0 and -90.0 <= node[1] <= 90.0:
                xs.append(float(node[0]))
                ys.append(float(node[1]))
            return
        for item in node:
            _walk_coords(item, xs, ys)


def _walk_geojson(node, xs, ys):
    if isinstance(node, dict):
        if node.get("type") == "FeatureCollection":
            for feature in node.get("features") or []:
                _walk_geojson(feature, xs, ys)
        elif node.get("type") == "Feature":
            _walk_geojson(node.get("geometry"), xs, ys)
        elif node.get("type") in ("Polygon", "MultiPolygon", "LineString",
                                  "MultiLineString", "Point", "MultiPoint"):
            _walk_coords(node.get("coordinates"), xs, ys)
        elif "geometry" in node:
            _walk_geojson(node.get("geometry"), xs, ys)
        else:
            for value in node.values():
                if isinstance(value, (dict, list)):
                    _walk_geojson(value, xs, ys)
    elif isinstance(node, (list, tuple)):
        for item in node:
            if isinstance(item, (dict, list, tuple)):
                _walk_geojson(item, xs, ys)


def bounds_from_geojson(obj) -> Optional[tuple]:
    """Return (west, south, east, north) covering every coordinate in obj."""
    if not obj:
        return None
    xs, ys = [], []
    _walk_geojson(obj, xs, ys)
    if not xs or not ys:
        return None
    west, east = min(xs), max(xs)
    south, north = min(ys), max(ys)
    if east <= west or north <= south:
        return None
    return (west, south, east, north)


def _lon_to_tile_x(lon: float, z: int) -> float:
    return (lon + 180.0) / 360.0 * (2 ** z)


def _lat_to_tile_y(lat: float, z: int) -> float:
    lat = max(min(lat, 85.05112878), -85.05112878)
    rad = math.radians(lat)
    return (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2.0 * (2 ** z)


def _tile_x_to_lon(x: int, z: int) -> float:
    return x / (2 ** z) * 360.0 - 180.0


def _tile_y_to_lat(y: int, z: int) -> float:
    n = math.pi - 2.0 * math.pi * y / (2 ** z)
    return math.degrees(math.atan(math.sinh(n)))


def _tile_range(bounds: tuple, z: int):
    west, south, east, north = bounds
    x0 = int(math.floor(_lon_to_tile_x(west, z) - 1e-9))
    x1 = int(math.floor(_lon_to_tile_x(east, z) - 1e-9))
    y0 = int(math.floor(_lat_to_tile_y(north, z) - 1e-9))
    y1 = int(math.floor(_lat_to_tile_y(south, z) - 1e-9))
    max_index = (2 ** z) - 1
    x0 = max(0, min(max_index, x0))
    x1 = max(0, min(max_index, x1))
    y0 = max(0, min(max_index, y0))
    y1 = max(0, min(max_index, y1))
    return x0, x1, y0, y1


def _padded_bounds(bounds: tuple):
    west, south, east, north = bounds
    span_lon = east - west
    span_lat = north - south
    pad_lon = span_lon * PADDING_FRACTION
    pad_lat = span_lat * PADDING_FRACTION
    return (west - pad_lon, south - pad_lat, east + pad_lon, north + pad_lat)


def _choose_zoom(padded_bounds: tuple) -> Optional[int]:
    for z in range(17, 9, -1):
        x0, x1, y0, y1 = _tile_range(padded_bounds, z)
        nx = x1 - x0 + 1
        ny = y1 - y0 + 1
        if nx * ny <= MAX_TILES and max(nx, ny) * TILE_SIZE <= MAX_PIXELS:
            return z
    return None


def _fetch_url(url: str, timeout: float = 10.0) -> Optional[bytes]:
    try:
        import urllib.request

        req = urllib.request.Request(
            url,
            headers={"User-Agent": "row-crop-dashboard/1.0 (offline build cache)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if getattr(response, "status", 200) != 200:
                return None
            data = response.read()
            return data or None
    except Exception:
        return None


def _tile_path(style: str, z: int, x: int, y: int) -> Path:
    ext = "jpg" if style == "esri" else "png"
    return _cache_root() / style / str(z) / str(x) / f"{y}.{ext}"


def _read_tile(style: str, z: int, x: int, y: int) -> Optional[bytes]:
    path = _tile_path(style, z, x, y)
    if path.exists():
        try:
            data = path.read_bytes()
            if data:
                return data
        except Exception:
            pass
    if style == "esri":
        url = ESRI_TILE_URL.format(z=z, x=x, y=y)
    else:
        url = OSM_TILE_URL.format(z=z, x=x, y=y)
    data = _fetch_url(url)
    if not data:
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    except Exception:
        pass
    return data


def _fetch_provider(style: str, z: int, x0: int, x1: int, y0: int, y1: int):
    tiles = {}
    coords = [
        (x, y)
        for y in range(y0, y1 + 1)
        for x in range(x0, x1 + 1)
    ]
    logger.info(
        "Fetching %s basemap tiles: z=%d, %d tiles", style, z, len(coords)
    )
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(lambda xy: (xy, _read_tile(style, z, xy[0], xy[1])), coords)
        )
    for (x, y), data in results:
        if not data:
            return None
        tiles[(x, y)] = data
    return tiles


def _stitch(tiles, x0: int, x1: int, y0: int, y1: int) -> Optional[bytes]:
    try:
        from PIL import Image
    except Exception:
        logger.warning("Pillow not available; skipping basemap")
        return None

    nx = x1 - x0 + 1
    ny = y1 - y0 + 1
    mosaic = Image.new("RGB", (nx * TILE_SIZE, ny * TILE_SIZE), "#e9e8e1")
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            data = tiles.get((x, y))
            if not data:
                return None
            try:
                tile = Image.open(io.BytesIO(data)).convert("RGB")
                if tile.size != (TILE_SIZE, TILE_SIZE):
                    tile = tile.resize((TILE_SIZE, TILE_SIZE))
                mosaic.paste(tile, ((x - x0) * TILE_SIZE, (y - y0) * TILE_SIZE))
            except Exception:
                return None
    out = io.BytesIO()
    mosaic.save(out, format="JPEG", quality=72, optimize=True)
    return out.getvalue()


def build_basemap(bounds: Optional[tuple]) -> Optional[dict]:
    """
    Fetch and stitch a satellite backdrop covering ``bounds``.

    Returns a JSON-serialisable dict with a JPEG data URI, the mosaic's
    lon/lat bounds, the padded view bounds, and an attribution line. Returns
    None when bounds are missing, the fetch fails, or basemaps are disabled
    with ROW_CROP_BASEMAP=0.
    """
    if not bounds:
        return None
    if os.environ.get("ROW_CROP_BASEMAP", "1").strip().lower() in ("0", "false", "no", "off"):
        return None

    padded = _padded_bounds(bounds)
    z = _choose_zoom(padded)
    if z is None:
        return None
    x0, x1, y0, y1 = _tile_range(padded, z)

    chosen = None
    for style, attribution in (("esri", ESRI_ATTRIBUTION), ("osm", OSM_ATTRIBUTION)):
        tiles = _fetch_provider(style, z, x0, x1, y0, y1)
        if not tiles:
            continue
        jpeg = _stitch(tiles, x0, x1, y0, y1)
        if jpeg:
            chosen = (style, attribution, jpeg)
            break

    if chosen is None:
        logger.warning("Satellite basemap unavailable; rendering maps without backdrop")
        return None

    style, attribution, jpeg = chosen
    uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
    mosaic_bounds = [
        round(_tile_x_to_lon(x0, z), 6),
        round(_tile_y_to_lat(y1 + 1, z), 6),
        round(_tile_x_to_lon(x1 + 1, z), 6),
        round(_tile_y_to_lat(y0, z), 6),
    ]
    view = [
        round(padded[0], 6),
        round(padded[1], 6),
        round(padded[2], 6),
        round(padded[3], 6),
    ]
    logger.info(
        "Basemap ready: %s z=%d, %dx%d tiles, %.0f KB JPEG",
        style, z, x1 - x0 + 1, y1 - y0 + 1, len(jpeg) / 1024.0,
    )
    return {
        "uri": uri,
        "bounds": mosaic_bounds,
        "view": view,
        "attribution": attribution,
        "source": style,
    }
