"""
Grower-facing field brief: one headline, three KPIs, evidence, and actions.

Every statement is derived from loaded data by explicit rules so the same code
can produce a different brief for each grower. Composite indices (custom
suitability, Field Risk Index) are deliberately not used here; the brief relies
on threshold flags, drainage composition, and raw NDVI only.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from constraints import CONSTRAINT

FERTILITY_STATUS_COLS = {
    "om_status": "organic matter",
    "awc_status": "available water",
    "cec_status": "CEC",
    "ph_status": "pH",
}

# Wet share = somewhat poorly + poorly + very poorly drained area.
WET_SHARE_HIGH = 0.80
SEASON_SHARE_DOMINANT = 0.75
NDVI_DROP_FLAG = 0.05
MAX_ACTIONS = 5


def _next_season(today: Optional[date] = None) -> int:
    today = today or date.today()
    return today.year + 1 if today.month >= 7 else today.year


def _ndvi_frame(ndvi_matrix: Optional[dict]) -> Optional[pd.DataFrame]:
    if not ndvi_matrix:
        return None
    rows = {}
    for field_id, years in ndvi_matrix.items():
        rows[field_id] = {
            int(year): values.get("mean_ndvi")
            for year, values in (years or {}).items()
            if values and values.get("mean_ndvi") is not None
        }
    df = pd.DataFrame.from_dict(rows, orient="index").sort_index(axis=1)
    df = df.dropna(how="all")
    return df if not df.empty else None


def _variance_shares(df: pd.DataFrame) -> tuple:
    """Two-way (field x year) sum-of-squares shares on complete rows."""
    complete = df.dropna()
    if complete.shape[0] < 2 or complete.shape[1] < 2:
        return None, None
    values = complete.values
    grand = values.mean()
    total = ((values - grand) ** 2).sum()
    if total <= 0:
        return None, None
    year_ss = complete.shape[0] * ((complete.mean(axis=0) - grand) ** 2).sum()
    field_ss = complete.shape[1] * ((complete.mean(axis=1) - grand) ** 2).sum()
    return float(year_ss / total), float(field_ss / total)


def _weather_by_year(weather_data: Optional[dict]) -> dict:
    if not weather_data:
        return {}
    first = next(iter(weather_data.values()), None) or {}
    return {
        int(row["year"]): float(row["precip_mm"])
        for row in first.get("by_year", [])
        if row.get("precip_mm") is not None
    }


def _join_fields(field_ids: list) -> str:
    if len(field_ids) <= 2:
        return " and ".join(field_ids)
    return ", ".join(field_ids[:-1]) + ", and " + field_ids[-1]


def _range(values: list, fmt: str) -> str:
    clean = [v for v in values if v is not None and not pd.isna(v)]
    if not clean:
        return "n/a"
    lo, hi = min(clean), max(clean)
    return fmt.format(lo) if abs(hi - lo) < 1e-9 else f"{fmt.format(lo)}–{fmt.format(hi)}"


def build_field_brief(
    ctx,
    soil_constraints: Optional[pd.DataFrame],
    drainage_profiles: Optional[dict],
    ndvi_matrix: Optional[dict],
    rotation_data: Optional[dict] = None,
    weather_data: Optional[dict] = None,
    today: Optional[date] = None,
) -> Optional[dict]:
    """
    Build the grower-facing brief.

    Returns a dict with ``headline``, ``subhead``, ``kpis``, ``season``,
    ``drainage``, ``actions``, ``confidence`` and per-field ``fields`` rows used
    by the brief figures, or None when constraint data is unavailable.
    """
    if soil_constraints is None or soil_constraints.empty:
        return None

    fields_df = soil_constraints.copy()
    n_fields = len(fields_df)
    next_season = _next_season(today)

    # ----- Per-field evidence -----
    drainage_profiles = drainage_profiles or {}
    fields_df["wet_share"] = [
        (drainage_profiles.get(fid) or {}).get("poor_share") for fid in fields_df["field_id"]
    ]
    fields_df["drainage_mix"] = [
        (drainage_profiles.get(fid) or {}).get("mix") or [] for fid in fields_df["field_id"]
    ]

    ndvi_df = _ndvi_frame(ndvi_matrix)
    latest_year = int(ndvi_df.columns.max()) if ndvi_df is not None else None
    first_year = int(ndvi_df.columns.min()) if ndvi_df is not None else None
    if ndvi_df is not None:
        latest = ndvi_df[latest_year]
        fields_df["ndvi_latest"] = fields_df["field_id"].map(latest)
        fields_df["ndvi_mean"] = fields_df["field_id"].map(ndvi_df.mean(axis=1))
        ndvi_median = float(latest.median())
    else:
        fields_df["ndvi_latest"] = np.nan
        fields_df["ndvi_mean"] = np.nan
        ndvi_median = None

    rotation_data = rotation_data or {}
    fields_df["corn_years"] = [
        (rotation_data.get(fid) or {}).get("corn_years") for fid in fields_df["field_id"]
    ]
    fields_df["rotation_years"] = [
        len((rotation_data.get(fid) or {}).get("rotation_sequence") or [])
        for fid in fields_df["field_id"]
    ]

    # ----- Flags -----
    drainage_limited = fields_df[fields_df["drainage_status"] == CONSTRAINT]
    fertility_mask = pd.Series(False, index=fields_df.index)
    fertility_hits = {}
    for col, label in FERTILITY_STATUS_COLS.items():
        hit = fields_df[col] == CONSTRAINT
        fertility_mask |= hit
        if hit.any():
            fertility_hits[label] = int(hit.sum())
    fertility_limited = fields_df[fertility_mask]

    year_share, field_share = (None, None)
    year_means = {}
    if ndvi_df is not None:
        year_share, field_share = _variance_shares(ndvi_df)
        year_means = {int(y): float(v) for y, v in ndvi_df.mean(axis=0).items()}

    precip = _weather_by_year(weather_data)
    season_rows = []
    for year in sorted(year_means):
        season_rows.append(
            {
                "year": year,
                "ndvi_mean": year_means[year],
                "ndvi_min": float(ndvi_df[year].min()),
                "ndvi_max": float(ndvi_df[year].max()),
                "precip_mm": precip.get(year),
            }
        )

    wet_vigor_r = None
    paired = fields_df[["wet_share", "ndvi_latest"]].dropna()
    if len(paired) >= 5 and paired["wet_share"].std() > 0 and paired["ndvi_latest"].std() > 0:
        wet_vigor_r = float(paired["wet_share"].corr(paired["ndvi_latest"]))

    # ----- Headline -----
    drainage_majority = len(drainage_limited) >= max(1, round(0.6 * n_fields))
    if drainage_majority and fertility_limited.empty:
        headline = "Water, not fertility, is what limits this farm."
        subhead = (
            f"{len(drainage_limited)} of {n_fields} fields are drainage-limited, and no field "
            f"has an organic matter, water-holding, CEC, or pH constraint."
        )
    elif fertility_hits:
        top_label, top_count = max(fertility_hits.items(), key=lambda kv: kv[1])
        headline = f"Low {top_label} is the most common soil constraint on this farm."
        subhead = f"{top_count} of {n_fields} fields fall below the {top_label} threshold."
    elif drainage_majority:
        headline = "Drainage is the most common soil constraint on this farm."
        subhead = f"{len(drainage_limited)} of {n_fields} fields are drainage-limited."
    else:
        headline = "No single soil constraint dominates this farm."
        subhead = "Constraints vary by field; review the field detail below."

    # ----- KPIs (max three) -----
    kpis = [
        {
            "value": f"{len(drainage_limited)} of {n_fields}",
            "label": "fields drainage-limited",
            "tone": "bad" if len(drainage_limited) else "good",
        },
        {
            "value": str(len(fertility_limited)),
            "label": "fields with a fertility constraint",
            "tone": "good" if fertility_limited.empty else "bad",
        },
    ]
    if year_share is not None:
        kpis.append(
            {
                "value": f"{year_share * 100:.0f}%",
                "label": "of canopy (NDVI) variation is season-to-season",
                "tone": "neutral",
            }
        )

    # ----- Season finding -----
    season = None
    if season_rows:
        first_mean = year_means[first_year]
        last_mean = year_means[latest_year]
        drops = (ndvi_df[first_year] - ndvi_df[latest_year]).dropna()
        wettest = sorted((y for y in precip if y in year_means), key=lambda y: -precip[y])[:2]
        lowest = sorted(year_means, key=lambda y: year_means[y])[:2]
        takeaway = (
            f"Every field moved together: farm-average NDVI went from {first_mean:.2f} in "
            f"{first_year} to {last_mean:.2f} in {latest_year}"
        )
        if not drops.empty:
            takeaway += f", and each field fell by {_range(drops.tolist(), '{:.2f}')}"
        takeaway += "."
        if year_share is not None and field_share is not None:
            takeaway += (
                f" Season explains {year_share * 100:.0f}% of the variation; "
                f"field-to-field differences explain {field_share * 100:.0f}%."
            )
        if wettest and set(wettest) == set(lowest):
            takeaway += (
                f" The two wettest seasons ({' and '.join(str(y) for y in sorted(wettest))}) "
                f"were also the two lowest-canopy seasons."
            )
        season = {
            "rows": season_rows,
            "first_year": first_year,
            "latest_year": latest_year,
            "year_share": year_share,
            "field_share": field_share,
            "takeaway": takeaway,
        }

    # ----- Drainage finding -----
    drainage = None
    if fields_df["wet_share"].notna().any():
        wet_values = fields_df["wet_share"].dropna()
        takeaway = (
            f"Wet soils (somewhat poorly to very poorly drained) cover "
            f"{_range((wet_values * 100).tolist(), '{:.0f}')}% of each field."
        )
        if wet_vigor_r is not None and latest_year is not None:
            strength = "moderate" if abs(wet_vigor_r) < 0.6 else "strong"
            direction = "weaker" if wet_vigor_r < 0 else "stronger"
            takeaway += (
                f" Wetter fields had {direction} {latest_year} canopy "
                f"({strength} relationship, r = {wet_vigor_r:.2f} across {len(paired)} fields)."
                .replace("r = -", "r = −")
            )
        drainage = {"takeaway": takeaway, "r": wet_vigor_r}

    # ----- Actions (rule-based, max five) -----
    actions = []

    wet_weak = fields_df[
        (fields_df["drainage_status"] == CONSTRAINT)
        & (fields_df["wet_share"] >= WET_SHARE_HIGH)
        & (ndvi_median is not None)
        & (fields_df["ndvi_latest"] < (ndvi_median if ndvi_median is not None else np.inf))
    ].sort_values("wet_share", ascending=False)
    wet_only = fields_df[
        (fields_df["drainage_status"] == CONSTRAINT)
        & (fields_df["wet_share"] >= WET_SHARE_HIGH)
        & ~fields_df["field_id"].isin(wet_weak["field_id"])
    ].sort_values("wet_share", ascending=False)

    if not wet_weak.empty:
        ids = wet_weak["field_id"].tolist()
        why = "; ".join(
            f"{r.field_id}: {r.wet_share * 100:.0f}% wet, NDVI {r.ndvi_latest:.3f}"
            for r in wet_weak.itertuples()
        )
        why += f" (farm median {ndvi_median:.3f} in {latest_year})."
        if not wet_only.empty:
            why += (
                f" Next in line: {_join_fields(wet_only['field_id'].tolist())} "
                f"(also ≥{WET_SHARE_HIGH * 100:.0f}% wet, canopy at or above median)."
            )
        actions.append(
            {
                "fields": ids,
                "action": "Walk these fields for wet spots and scope tile drainage",
                "why": why,
                "when": f"Before {next_season} planting",
                "confidence": "Medium",
                "revisit_if": "Yield maps show no penalty in the wet areas",
            }
        )

    erosion_primary = fields_df[fields_df["primary_factor"] == "Erosion"]
    if not erosion_primary.empty:
        ids = erosion_primary["field_id"].tolist()
        notes = []
        for r in erosion_primary.itertuples():
            level = "a constraint" if r.primary_status == CONSTRAINT else "a watch item"
            note = (
                f"{r.field_id}: drainage is not a constraint here; "
                f"{str(r.erosion).lower()} erosion risk is {level} and its top flag"
            )
            if r.corn_years and r.rotation_years and r.corn_years / r.rotation_years >= 0.8:
                note += f"; corn in {r.corn_years} of {r.rotation_years} seasons"
            notes.append(note)
        actions.append(
            {
                "fields": ids,
                "action": "Scout for erosion and review residue and rotation",
                "why": "; ".join(notes) + ".",
                "when": f"Spring {next_season}, before tillage",
                "confidence": "Medium",
                "revisit_if": "No erosion is found on the ground",
            }
        )

    if fertility_limited.empty:
        actions.append(
            {
                "fields": ["All fields"],
                "action": "Hold off on organic matter, lime, or other soil-building spending",
                "why": (
                    f"Every field is adequate: OM {_range(fields_df['om_pct'].tolist(), '{:.1f}')}%, "
                    f"available water {_range(fields_df['awc_cm'].tolist(), '{:.0f}')} cm, "
                    f"CEC {_range(fields_df['cec'].tolist(), '{:.0f}')} cmol(+)/kg, "
                    f"pH {_range(fields_df['ph'].tolist(), '{:.1f}')}."
                ),
                "when": f"{next_season} budget",
                "confidence": "High",
                "revisit_if": "A lab soil test flags a deficiency",
            }
        )
    else:
        ids = fertility_limited["field_id"].tolist()
        actions.append(
            {
                "fields": ids,
                "action": "Soil-test these fields before amending",
                "why": "Below threshold for " + ", ".join(
                    f"{label} ({count} field{'s' if count != 1 else ''})"
                    for label, count in fertility_hits.items()
                ) + ".",
                "when": f"Before {next_season} planting",
                "confidence": "Medium",
                "revisit_if": "Lab results are within range",
            }
        )

    if (
        season
        and year_means[first_year] - year_means[latest_year] > NDVI_DROP_FLAG
        and year_share is not None
        and year_share >= SEASON_SHARE_DOMINANT
    ):
        actions.append(
            {
                "fields": ["All fields"],
                "action": (
                    f"Check {latest_year - 1}–{latest_year} yield maps and imagery dates "
                    f"before changing management"
                ),
                "why": (
                    f"Farm-wide NDVI fell from {year_means[first_year]:.2f} to "
                    f"{year_means[latest_year]:.2f}, on every field at once. That points to "
                    f"season or imagery timing, not one field."
                ),
                "when": f"Before {next_season} input orders",
                "confidence": "High",
                "revisit_if": "Yields fell as much as NDVI did",
            }
        )

    actions = actions[:MAX_ACTIONS]
    for i, action in enumerate(actions, start=1):
        action["priority"] = i

    confidence = (
        "Medium. Soil values are USDA SSURGO survey estimates, not lab tests, and NDVI "
        "is a seasonal satellite composite that has not been checked against yield. "
        "Treat drainage as the leading explanation to confirm in the field."
    )

    field_rows = []
    for r in fields_df.itertuples():
        field_rows.append(
            {
                "field_id": r.field_id,
                "wet_share": None if pd.isna(r.wet_share) else float(r.wet_share),
                "ndvi_latest": None if pd.isna(r.ndvi_latest) else float(r.ndvi_latest),
                "drainage_mix": r.drainage_mix,
                "primary_factor": r.primary_factor,
                "group": (
                    "act" if r.field_id in set(wet_weak["field_id"]) else
                    "next" if r.field_id in set(wet_only["field_id"]) else
                    "erosion" if r.field_id in set(erosion_primary["field_id"]) else
                    "other"
                ),
            }
        )

    return {
        "headline": headline,
        "subhead": subhead,
        "kpis": kpis[:3],
        "season": season,
        "drainage": drainage,
        "actions": actions,
        "confidence": confidence,
        "fields": field_rows,
        "latest_year": latest_year,
        "ndvi_median": ndvi_median,
        "next_season": next_season,
    }
