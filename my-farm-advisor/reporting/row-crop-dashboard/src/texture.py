"""
USDA soil texture triangle geometry, classification, and palette.

Vertices and class polygons follow the canonical ``USDA.TT`` definition from the
R ``soiltexture`` package (26 shared points, 12 texture classes). Coordinates
are stored as percentages ``(clay, silt, sand)`` so each triplet sums to 100.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional, Sequence

SQRT3_2 = math.sqrt(3.0) / 2.0

# 26 shared vertices, keyed 1..26, as (clay %, silt %, sand %).
USDA_POINTS = {
    1: (55.0, 0.0, 45.0),
    2: (60.0, 40.0, 0.0),
    3: (35.0, 0.0, 65.0),
    4: (35.0, 20.0, 45.0),
    5: (40.0, 15.0, 45.0),
    6: (40.0, 40.0, 20.0),
    7: (40.0, 60.0, 0.0),
    8: (20.0, 0.0, 80.0),
    9: (20.0, 27.5, 52.5),
    10: (27.5, 27.5, 45.0),
    11: (27.5, 50.0, 22.5),
    12: (27.5, 52.5, 20.0),
    13: (27.5, 72.5, 0.0),
    14: (15.0, 0.0, 85.0),
    15: (10.0, 0.0, 90.0),
    16: (7.5, 40.0, 52.5),
    17: (7.5, 50.0, 42.5),
    18: (12.5, 80.0, 7.5),
    19: (12.5, 87.5, 0.0),
    20: (0.0, 15.0, 85.0),
    21: (0.0, 30.0, 70.0),
    22: (0.0, 50.0, 50.0),
    23: (0.0, 80.0, 20.0),
    24: (100.0, 0.0, 0.0),
    25: (0.0, 0.0, 100.0),
    26: (0.0, 100.0, 0.0),
}

# Canonical USDA class polygons, in display order from fine to coarse.
USDA_POLYGONS = {
    "clay": {"name": "Clay", "points": [24, 1, 5, 6, 2], "color": "#d9b3a3"},
    "silty_clay": {"name": "Silty Clay", "points": [2, 6, 7], "color": "#e2c2ae"},
    "sandy_clay": {"name": "Sandy Clay", "points": [1, 3, 4, 5], "color": "#d6a48e"},
    "clay_loam": {"name": "Clay Loam", "points": [5, 4, 10, 11, 12, 6], "color": "#cfe0b4"},
    "silty_clay_loam": {
        "name": "Silty Clay Loam",
        "points": [6, 12, 13, 7],
        "color": "#dce8c4",
    },
    "sandy_clay_loam": {
        "name": "Sandy Clay Loam",
        "points": [3, 8, 9, 10, 4],
        "color": "#e8d5a6",
    },
    "loam": {"name": "Loam", "points": [10, 9, 16, 17, 11], "color": "#bfd7a7"},
    "silt_loam": {
        "name": "Silt Loam",
        "points": [11, 17, 22, 23, 18, 19, 13, 12],
        "color": "#cadceb",
    },
    "sandy_loam": {
        "name": "Sandy Loam",
        "points": [8, 14, 21, 22, 17, 16, 9],
        "color": "#e7d9b6",
    },
    "silt": {"name": "Silt", "points": [18, 23, 26, 19], "color": "#d8e5f1"},
    "loamy_sand": {"name": "Loamy Sand", "points": [14, 15, 20, 21], "color": "#ecdfc2"},
    "sand": {"name": "Sand", "points": [15, 25, 20], "color": "#f1e5c9"},
}

# Display-name lookup for quick palette access (used by the report JS payload).
TEXTURE_CLASS_COLORS = {spec["name"]: spec["color"] for spec in USDA_POLYGONS.values()}

# Hand-tuned in-polygon anchors (clay %, silt %) for class labels.
LABEL_ANCHORS = {
    "clay": (65.0, 18.0),
    "silty_clay": (50.0, 47.0),
    "sandy_clay": (43.0, 8.0),
    "clay_loam": (32.0, 33.0),
    "silty_clay_loam": (33.0, 55.0),
    "sandy_clay_loam": (27.0, 12.0),
    "loam": (18.0, 40.0),
    "silt_loam": (14.0, 62.0),
    "sandy_loam": (9.0, 25.0),
    "silt": (6.0, 87.0),
    "loamy_sand": (6.0, 10.0),
    "sand": (3.0, 5.0),
}


def ternary_to_xy(clay: float, silt: float) -> tuple[float, float]:
    """
    Map (clay %, silt %) to equilateral-triangle Cartesian coordinates.

    Vertices: sand at (0, 0), silt at (1, 0), clay at (0.5, sqrt(3)/2).
    """
    clay = max(0.0, min(100.0, float(clay)))
    silt = max(0.0, min(100.0, float(silt)))
    x = silt / 100.0 + 0.5 * clay / 100.0
    y = SQRT3_2 * clay / 100.0
    return x, y


def polygon_vertices(key: str) -> list[tuple[float, float]]:
    """Return the (clay, silt) vertices for a class polygon."""
    spec = USDA_POLYGONS[key]
    return [(USDA_POINTS[pid][0], USDA_POINTS[pid][1]) for pid in spec["points"]]


def polygon_xy(key: str) -> list[tuple[float, float]]:
    """Return Cartesian vertices for a class polygon (closed implicitly)."""
    return [ternary_to_xy(clay, silt) for clay, silt in polygon_vertices(key)]


def _point_in_polygon(
    point: tuple[float, float], vertices: Sequence[tuple[float, float]]
) -> bool:
    """Ray-casting point-in-polygon test."""
    x, y = point
    inside = False
    n = len(vertices)
    j = n - 1
    for i in range(n):
        xi, yi = vertices[i]
        xj, yj = vertices[j]
        # Check whether the horizontal ray crosses this edge.
        crosses = (yi > y) != (yj > y)
        if crosses:
            x_intersect = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_intersect:
                inside = not inside
        j = i
    return inside


def classify(
    clay: Optional[float],
    silt: Optional[float],
    sand: Optional[float] = None,
    default: str = "Unknown",
) -> str:
    """Return the USDA texture class display name for a composition."""
    try:
        clay_f = float(clay)
        silt_f = float(silt)
    except (TypeError, ValueError):
        return default
    if clay_f != clay_f or silt_f != silt_f:  # NaN
        return default
    if sand is not None:
        try:
            sand_f = float(sand)
            total = clay_f + silt_f + sand_f
            if total > 0:
                clay_f, silt_f = clay_f / total * 100.0, silt_f / total * 100.0
        except (TypeError, ValueError):
            pass
    else:
        total = clay_f + silt_f
        if total > 100.0 + 1e-6:
            clay_f, silt_f = clay_f / total * 100.0, silt_f / total * 100.0

    point = ternary_to_xy(clay_f, silt_f)
    for key, spec in USDA_POLYGONS.items():
        verts = [ternary_to_xy(c, s) for c, s in polygon_vertices(key)]
        if _point_in_polygon(point, verts):
            return spec["name"]
    return default


def class_for_point(clay: float, silt: float) -> str:
    """Convenience wrapper around :func:`classify`."""
    return classify(clay, silt)


def iter_polygon_xy() -> Iterable[tuple[str, list[tuple[float, float]]]]:
    """Yield ``(display_name, cartesian_vertices)`` for every class."""
    for key, spec in USDA_POLYGONS.items():
        yield spec["name"], polygon_xy(key)
