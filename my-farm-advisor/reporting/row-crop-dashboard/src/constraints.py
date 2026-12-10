"""
Transparent SSURGO soil-constraint profiling.

This module deliberately does **not** produce a weighted composite score. It
rates each SSURGO-derived soil indicator against documented thresholds, flags
limiting factors, and ranks fields for sampling. The existing custom
``soil_health_score`` remains a separate, clearly labelled relative screen.
"""

from __future__ import annotations

import logging
import math
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Status vocabulary
# ---------------------------------------------------------------------------
GOOD = "good"
WATCH = "watch"
CONSTRAINT = "constraint"
UNKNOWN = "unknown"

STATUS_LABEL = {
    GOOD: "Adequate",
    WATCH: "Watch",
    CONSTRAINT: "Constraint",
    UNKNOWN: "No data",
}

STATUS_SCORE = {
    GOOD: 0,
    WATCH: 1,
    CONSTRAINT: 2,
}

# Tie-break order used only to pick the one indicator to investigate first.
# It is a documented triage order, not a weighted scientific index.
PRIMARY_PRIORITY = [
    "drainage",
    "organic_matter",
    "available_water",
    "ph",
    "erosion",
    "cec",
    "bulk_density",
]

# ---------------------------------------------------------------------------
# Indicator registry
# ---------------------------------------------------------------------------
# Threshold wording is mirrored in the dashboard card and docs.
INDICATOR_SPECS = [
    {
        "key": "organic_matter",
        "label": "Organic matter",
        "short": "OM",
        "unit": "%",
        "value_col": "om_pct",
        "status_col": "om_status",
        "good": ">= 3.0%",
        "watch": "2.0-2.9%",
        "constraint": "< 2.0%",
    },
    {
        "key": "available_water",
        "label": "Available water",
        "short": "AWC",
        "unit": "cm",
        "value_col": "awc_cm",
        "status_col": "awc_status",
        "good": ">= 22 cm",
        "watch": "15-21 cm",
        "constraint": "< 15 cm",
    },
    {
        "key": "cec",
        "label": "CEC",
        "short": "CEC",
        "unit": "cmol(+)/kg",
        "value_col": "cec",
        "status_col": "cec_status",
        "good": ">= 15 cmol(+)/kg",
        "watch": "10-14 cmol(+)/kg",
        "constraint": "< 10 cmol(+)/kg",
    },
    {
        "key": "ph",
        "label": "pH",
        "short": "pH",
        "unit": "",
        "value_col": "ph",
        "status_col": "ph_status",
        "good": "6.0-7.0",
        "watch": "5.6-5.9 or 7.1-7.8",
        "constraint": "< 5.6 or > 7.8",
    },
    {
        "key": "drainage",
        "label": "Drainage",
        "short": "Drain",
        "unit": "",
        "value_col": "drainage",
        "status_col": "drainage_status",
        "good": "Well / moderately well",
        "watch": "Somewhat poorly / excessive",
        "constraint": "Poorly / very poorly",
    },
    {
        "key": "erosion",
        "label": "Erosion",
        "short": "Ero",
        "unit": "",
        "value_col": "erosion",
        "status_col": "erosion_status",
        "good": "None",
        "watch": "Slight / moderate",
        "constraint": "Severe",
    },
]

INDICATOR_BY_KEY = {spec["key"]: spec for spec in INDICATOR_SPECS}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def _first(soil: dict, *keys):
    """Return the first present, non-missing value from a soil row."""
    for key in keys:
        if key in soil:
            value = soil.get(key)
            if not _is_missing(value):
                return value
    return None


def _num(value) -> Optional[float]:
    if _is_missing(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _text(value) -> str:
    if _is_missing(value):
        return ""
    return str(value).strip()


# ---------------------------------------------------------------------------
# Indicator ratings
# ---------------------------------------------------------------------------
def _rate_organic_matter(value: Optional[float]) -> str:
    if value is None:
        return UNKNOWN
    if value >= 3.0:
        return GOOD
    if value >= 2.0:
        return WATCH
    return CONSTRAINT


def _rate_available_water(value: Optional[float]) -> str:
    if value is None:
        return UNKNOWN
    if value >= 22.0:
        return GOOD
    if value >= 15.0:
        return WATCH
    return CONSTRAINT


def _rate_cec(value: Optional[float]) -> str:
    if value is None:
        return UNKNOWN
    if value >= 15.0:
        return GOOD
    if value >= 10.0:
        return WATCH
    return CONSTRAINT


def _rate_ph(value: Optional[float]) -> str:
    if value is None:
        return UNKNOWN
    if 6.0 <= value <= 7.0:
        return GOOD
    if 5.6 <= value < 6.0 or 7.0 < value <= 7.8:
        return WATCH
    return CONSTRAINT


def _rate_drainage(value) -> str:
    text = _text(value).lower()
    if not text:
        return UNKNOWN
    if "somewhat poorly" in text:
        return WATCH
    if "very poorly" in text or "poorly" in text:
        return CONSTRAINT
    if "excessively" in text:
        return WATCH
    if "moderately well" in text or "well" in text:
        return GOOD
    return WATCH


def _rate_erosion(value) -> str:
    text = _text(value).lower()
    if not text:
        return UNKNOWN
    if "severe" in text:
        return CONSTRAINT
    if "moderate" in text or "slight" in text:
        return WATCH
    if "none" in text:
        return GOOD
    return WATCH


def _rate_bulk_density(value: Optional[float]) -> str:
    if value is None:
        return UNKNOWN
    if value >= 1.7:
        return CONSTRAINT
    if value >= 1.5:
        return WATCH
    return GOOD


def _fmt_value(key: str, value) -> str:
    if _is_missing(value):
        return "-"
    if key == "organic_matter":
        return f"{float(value):.1f}%"
    if key == "available_water":
        return f"{float(value):.0f} cm"
    if key == "cec":
        return f"{float(value):.1f}"
    if key == "ph":
        return f"{float(value):.2f}"
    if key == "bulk_density":
        return f"{float(value):.2f} g/cm3"
    return _text(value)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def compute_soil_constraints(
    fields: list,
    soil_data: Optional[dict],
) -> Optional[pd.DataFrame]:
    """
    Build a transparent per-field constraint profile from SSURGO data.

    Each indicator is rated ``good`` / ``watch`` / ``constraint`` against the
    documented thresholds in :data:`INDICATOR_SPECS`. No weights are applied.

    Returns a DataFrame with one row per field and:
        field_id, indicator values and statuses, constraint_count, watch_count,
        primary_factor, primary_label, primary_value, primary_detail,
        primary_status, sampling_priority.

    Returns ``None`` when there is no usable soil data.
    """
    if not fields or not soil_data:
        logger.warning("No fields or soil data for constraint profiling")
        return None

    rows = []
    for field in fields:
        field_id = field.get("field_id")
        soil = soil_data.get(field_id)
        if not field_id or not soil:
            continue

        om = _num(_first(soil, "avg_om_pct", "om", "om_r"))
        awc = _num(_first(soil, "total_aws_cm", "awc_cm", "awc", "awc_r"))
        cec = _num(_first(soil, "avg_cec", "cec", "cec7_r"))
        ph = _num(_first(soil, "avg_ph", "ph", "ph1to1h2o_r"))
        drainage = _text(_first(soil, "drainage_class", "drainagecl", "drainage"))
        erosion = _text(_first(soil, "erosion_risk", "erosion"))
        bd = _num(_first(soil, "bulk_density", "dbthirdbar_r", "bd"))

        statuses = {
            "organic_matter": _rate_organic_matter(om),
            "available_water": _rate_available_water(awc),
            "cec": _rate_cec(cec),
            "ph": _rate_ph(ph),
            "drainage": _rate_drainage(drainage),
            "erosion": _rate_erosion(erosion),
            "bulk_density": _rate_bulk_density(bd),
        }

        constraint_count = sum(1 for s in statuses.values() if s == CONSTRAINT)
        watch_count = sum(1 for s in statuses.values() if s == WATCH)
        unknown_count = sum(1 for s in statuses.values() if s == UNKNOWN)

        # Pick the most severe indicator; tie-break by the documented order.
        ranked = [
            (statuses[key], key)
            for key in statuses
            if statuses[key] in (GOOD, WATCH, CONSTRAINT)
        ]
        primary_key = None
        primary_status = UNKNOWN
        if ranked:
            worst = max(STATUS_SCORE[status] for status, _ in ranked)
            candidates = [key for status, key in ranked if STATUS_SCORE[status] == worst]
            candidates.sort(
                key=lambda key: PRIMARY_PRIORITY.index(key)
                if key in PRIMARY_PRIORITY
                else len(PRIMARY_PRIORITY)
            )
            primary_key = candidates[0] if candidates else None
            primary_status = statuses[primary_key] if primary_key else UNKNOWN

        raw_lookup = {
            "organic_matter": om,
            "available_water": awc,
            "cec": cec,
            "ph": ph,
            "drainage": drainage,
            "erosion": erosion,
            "bulk_density": bd,
        }
        spec = INDICATOR_BY_KEY.get(primary_key)
        primary_label = spec["label"] if spec else "None"
        primary_value = (
            _fmt_value(primary_key, raw_lookup.get(primary_key))
            if primary_key
            else "-"
        )

        rows.append(
            {
                "field_id": field_id,
                "om_pct": om,
                "om_status": statuses["organic_matter"],
                "awc_cm": awc,
                "awc_status": statuses["available_water"],
                "cec": cec,
                "cec_status": statuses["cec"],
                "ph": ph,
                "ph_status": statuses["ph"],
                "drainage": drainage,
                "drainage_status": statuses["drainage"],
                "erosion": erosion,
                "erosion_status": statuses["erosion"],
                "bulk_density": bd,
                "bulk_density_status": statuses["bulk_density"],
                "constraint_count": constraint_count,
                "watch_count": watch_count,
                "unknown_count": unknown_count,
                "primary_key": primary_key or "",
                "primary_factor": primary_label,
                "primary_value": primary_value,
                "primary_detail": f"{primary_label}: {primary_value}" if primary_key else "No data",
                "primary_status": primary_status,
            }
        )

    if not rows:
        logger.warning("No fields with soil data for constraint profiling")
        return None

    df = pd.DataFrame(rows)

    # Sampling priority: most constraints first, then watches, then field id.
    # This is a triage heuristic, not a score.
    df = df.sort_values(
        ["constraint_count", "watch_count", "field_id"],
        ascending=[False, False, True],
    ).reset_index(drop=True)
    df["sampling_priority"] = range(1, len(df) + 1)

    return df


def constraint_threshold_rows() -> list:
    """Return threshold rows for display in docs and the dashboard."""
    return [
        {
            "Indicator": spec["label"],
            "Adequate": spec["good"],
            "Watch": spec["watch"],
            "Constraint": spec["constraint"],
        }
        for spec in INDICATOR_SPECS
    ]

