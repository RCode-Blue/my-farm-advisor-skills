"""
Live weather helpers: current-season heat load from NASA POWER.

NASA POWER's daily point API is free and needs no API key, so the dashboard can
show how the current growing season is tracking against the 2022 precedent.
Every network or parse failure degrades quietly to ``None`` so the caller can
fall back to the stored historical record; a build never fails on weather.

Set ``ROW_CROP_DISABLE_LIVE_WEATHER=1`` to skip the network entirely (useful
for offline builds and tests). Responses are cached per location/year/window in
``$XDG_CACHE_HOME/row-crop-dashboard/live_weather`` to keep repeated builds
fast and to avoid hammering the public API.
"""

from __future__ import annotations

import json
import logging
import os
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

NASA_POWER_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
HEAT_THRESHOLD_C = 32.0
DEFAULT_TIMEOUT_S = 12
_FILL = -900.0


def _farm_path(ctx) -> Path:
    return (
        Path(ctx.data_root)
        / "growers"
        / ctx.grower_slug
        / "farms"
        / ctx.farm_slug
    )


def _ring_coords(geometry: dict):
    """Yield every (lon, lat) pair in a GeoJSON geometry."""
    kind = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if kind == "Polygon":
        for ring in coords:
            for point in ring:
                if len(point) >= 2:
                    yield point[0], point[1]
    elif kind == "MultiPolygon":
        for polygon in coords:
            for ring in polygon:
                for point in ring:
                    if len(point) >= 2:
                        yield point[0], point[1]


def farm_centroid(ctx) -> Optional[tuple[float, float]]:
    """Mean vertex of every field boundary, in lon/lat. None when unavailable."""
    farm_path = _farm_path(ctx)
    lon_total = lat_total = 0.0
    count = 0
    for field in getattr(ctx, "fields", []) or []:
        boundary_rel = field.get("boundary_file")
        if not boundary_rel:
            continue
        boundary = farm_path / "fields" / field["field_id"] / boundary_rel
        if not boundary.exists():
            continue
        try:
            payload = json.loads(boundary.read_text())
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("Could not read boundary %s: %s", boundary, exc)
            continue
        features = payload.get("features") or []
        for feature in features:
            geometry = feature.get("geometry") or {}
            for lon, lat in _ring_coords(geometry):
                lon_total += lon
                lat_total += lat
                count += 1
    if not count:
        return None
    return lon_total / count, lat_total / count


def _cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "row-crop-dashboard" / "live_weather"


def _season_window(ctx) -> tuple[int, int]:
    """Return (first_month, last_month) of the farm's growing season."""
    try:
        from regions import get_region

        region = get_region(ctx.farm_metadata)
        return region.season_start_month, region.season_end_month
    except Exception:  # pragma: no cover - defensive
        return 4, 9


def _fetch_t2m_max(
    lon: float, lat: float, start: date, end: date
) -> Optional[dict[str, float]]:
    query = urllib.parse.urlencode(
        {
            "parameters": "T2M_MAX",
            "community": "AG",
            "longitude": f"{lon:.4f}",
            "latitude": f"{lat:.4f}",
            "start": start.strftime("%Y%m%d"),
            "end": end.strftime("%Y%m%d"),
            "format": "JSON",
        }
    )
    url = f"{NASA_POWER_URL}?{query}"
    try:
        with urllib.request.urlopen(url, timeout=DEFAULT_TIMEOUT_S) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # network, HTTP, timeout, JSON
        logger.info("NASA POWER lookup failed (%s); using stored record", exc)
        return None

    series = (
        payload.get("properties", {}).get("parameter", {}).get("T2M_MAX")
    )
    if not isinstance(series, dict):
        logger.info("NASA POWER response missing T2M_MAX; using stored record")
        return None
    return series


def current_heat_days(ctx) -> Optional[dict]:
    """
    Season-to-date count of days with T2M_MAX > 32 C for the current year.

    Uses the same growing-season window as the stored weather tables, so the
    number is directly comparable with the historical 2022 figure (68 days).
    Returns ``None`` when the season has not started, the location is unknown,
    the live lookup fails, or live weather is disabled.
    """
    if os.environ.get("ROW_CROP_DISABLE_LIVE_WEATHER", "").strip() in {
        "1",
        "true",
        "yes",
    }:
        return None

    centroid = farm_centroid(ctx)
    if centroid is None:
        return None
    lon, lat = centroid

    today = date.today()
    year = today.year
    first_month, last_month = _season_window(ctx)

    start = date(year, first_month, 1)
    if last_month == 12:
        season_end = date(year, 12, 31)
    else:
        season_end = date(year, last_month + 1, 1) - timedelta(days=1)
    end = min(today, season_end)
    if end < start:
        return None

    cache_key = f"{lat:.4f}_{lon:.4f}_{year}_{first_month}_{last_month}"
    cache_file = _cache_dir() / f"{cache_key}.json"
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text())
            if cached.get("end") == end.isoformat():
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    series = _fetch_t2m_max(lon, lat, start, end)
    if series is None:
        return None

    values = [
        value
        for value in series.values()
        if isinstance(value, (int, float)) and value > _FILL
    ]
    if not values:
        return None

    result = {
        "days": int(sum(1 for value in values if value > HEAT_THRESHOLD_C)),
        "year": year,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "source": "NASA POWER",
        "complete_season": end >= season_end,
    }

    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(result))
    except OSError as exc:  # pragma: no cover - cache is best-effort
        logger.debug("Could not write weather cache %s: %s", cache_file, exc)

    return result
