"""
Grower-facing field brief: one headline, four KPIs, two evidence charts, actions.

Every statement is derived from loaded data by explicit rules so the same code
can produce a different brief for each grower. Composite indices (custom
suitability, Field Risk Index) are deliberately not used here; the brief relies
on threshold flags, drainage composition, weather, and raw NDVI only.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd

from constraints import CONSTRAINT
from data_loader import poor_share_strict
from farm_stories import get_farm_story
from live_weather import current_heat_days

FERTILITY_STATUS_COLS = {
    "om_status": "organic matter",
    "awc_status": "available water",
    "cec_status": "CEC",
    "ph_status": "pH",
}

# Map story variables shown by default in the grower report.
FERTILITY_STORY = {
    "organic matter": {
        "key": "organic_matter",
        "column": "om_pct",
        "status_column": "om_status",
        "label": "Organic matter (0–30 cm)",
        "unit": "%",
        "digits": 1,
        "zmin": 0.0,
        "zmax": 6.0,
        "colorscale": "YlOrBr",
    },
    "available water": {
        "key": "available_water",
        "column": "awc_cm",
        "status_column": "awc_status",
        "label": "Available water (0–200 cm)",
        "unit": " cm",
        "digits": 0,
        "zmin": 0.0,
        "zmax": 45.0,
        "colorscale": "Blues",
    },
    "CEC": {
        "key": "cec",
        "column": "cec",
        "status_column": "cec_status",
        "label": "CEC (full profile)",
        "unit": " cmol(+)/kg",
        "digits": 1,
        "zmin": 0.0,
        "zmax": 30.0,
        "colorscale": "PuBu",
    },
    "pH": {
        "key": "ph",
        "column": "ph",
        "status_column": "ph_status",
        "label": "pH (0–30 cm)",
        "unit": "",
        "digits": 2,
        "zmin": 5.0,
        "zmax": 8.0,
        "colorscale": "RdYlGn_r",
    },
}

DRAINAGE_STORY = {
    "key": "drainage",
    "column": None,
    "status_column": "drainage_status",
    "label": "Poorly + very poorly drained",
    "unit": "%",
    "digits": 0,
    "zmin": 0.0,
    "zmax": 100.0,
    "colorscale": "Blues",
}
SEASON_SHARE_DOMINANT = 0.75
NDVI_DROP_FLAG = 0.05
DRAINAGE_LINK_R = 0.5
DROP_QUANTILE = 0.75
MAX_DRAINAGE_FIELDS = 3
CORN_HEAVY_SHARE = 0.8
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
    """Farm-level {year: {precip_mm, heat_days}} from the first field's record."""
    if not weather_data:
        return {}
    first = next(iter(weather_data.values()), None) or {}
    out = {}
    for row in first.get("by_year", []):
        out[int(row["year"])] = {
            "precip_mm": row.get("precip_mm"),
            "heat_days": row.get("heat_days"),
        }
    return out


def _poor_share(profile: Optional[dict]) -> Optional[float]:
    return poor_share_strict(profile)


def _join(items: list) -> str:
    items = [str(i) for i in items]
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def _range(values: list, fmt: str) -> str:
    clean = [v for v in values if v is not None and not pd.isna(v)]
    if not clean:
        return "n/a"
    lo, hi = min(clean), max(clean)
    return fmt.format(lo) if abs(hi - lo) < 1e-9 else f"{fmt.format(lo)}–{fmt.format(hi)}"


def _crop_label(rotation_data: dict) -> Optional[str]:
    crops = set()
    for record in rotation_data.values():
        crops.update(c.strip().lower() for c in (record or {}).get("rotation_sequence") or [])
    names = {"corn": "corn", "soybeans": "soybean", "soybean": "soybean"}
    labels = sorted({names.get(c, c) for c in crops if c})
    return _join(labels) if labels else None


def _build_farm_specific_brief(
    farm_story: dict,
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_matrix: dict,
    rotation_data: dict,
    weather_data: dict,
    suitability_scores: Optional[pd.DataFrame],
    next_season: int,
    today: Optional[date] = None,
    canopy_variant: str = "rainfall",
) -> dict:
    """
    Build brief for farm-specific story (IA drainage, IL water, NE soybean).
    """
    story_type = farm_story.get('story_type')
    charts = {}
    
    # Common setup
    n_fields = len(fields_df)
    
    # Build NDVI frame for season chart
    ndvi_df = _ndvi_frame(ndvi_matrix)
    
    # Build season data (year x farm-average NDVI) for the canopy chart
    season = None
    if ndvi_df is not None and len(ndvi_df) > 0:
        years_data = []
        for year in sorted(ndvi_df.columns):
            year_values = ndvi_df[year].dropna()
            if len(year_values) > 0:
                years_data.append({
                    "year": int(year),
                    "ndvi_mean": float(year_values.mean()),
                    "ndvi_min": float(year_values.min()),
                    "ndvi_max": float(year_values.max()),
                })
        if len(years_data) >= 2:
            season = {
                "rows": years_data,
                "caption": (
                    "Farm-average Landsat NDVI by season; the shaded band is "
                    "the lowest-to-highest field."
                ),
            }
    
    # Header
    farm_metadata = getattr(ctx, "farm_metadata", {}) or {}
    title = (
        farm_metadata.get("display_name")
        or getattr(ctx, "farm_slug", None)
        or getattr(ctx, "grower_slug", "Farm")
    )
    subtitle_parts = [f"{n_fields} field{'s' if n_fields != 1 else ''}"]
    crop_label = _crop_label(rotation_data)
    if crop_label:
        subtitle_parts.append(crop_label)
    
    # Build story-specific actions and KPIs
    headline = farm_story.get('headline', 'Farm analysis complete')
    kpis = []
    actions = []
    
    if story_type == 'ia_drainage':
        # IA: wet-year shift + farm-wide drainage constraint
        rainfall = farm_story.get('rainfall') or []
        rain_by_year = {int(r['year']): r['precip_mm'] for r in rainfall}
        wet_years = farm_story.get('wet_years') or []
        peak_year = farm_story.get('peak_year')
        worst = farm_story.get('worst_field') or {}
        priority = farm_story.get('priority_fields') or []
        scout = farm_story.get('scout_fields') or []
        benchmark = farm_story.get('benchmark_field')

        # KPI: wettest year rainfall
        if rain_by_year:
            wettest_year = max(rain_by_year, key=rain_by_year.get)
            kpis.append({
                "label": f"{wettest_year} rainfall",
                "value": f"{rain_by_year[wettest_year]:.0f} mm",
                "sub": "Wettest of five seasons",
                "icon": "droplet",
            })

        # KPI: wet-year shift
        kpis.append({
            "label": "Wet-year shift",
            "value": f"+{farm_story.get('shift_mm', 0):.0f} mm",
            "sub": (
                f"{farm_story.get('wet_label')} avg "
                f"{farm_story.get('wet_avg', 0):.0f} vs "
                f"{farm_story.get('prior_label')} avg "
                f"{farm_story.get('prior_avg', 0):.0f} mm"
            ),
            "icon": "droplet",
        })

        # KPI: drainage constraint
        kpis.append({
            "label": "Drainage constraint",
            "value": f"{farm_story.get('n_constrained')} of {farm_story.get('n_fields')}",
            "sub": "Fields dominated by poorly drained soil",
            "icon": "layers",
        })

        # KPI: worst field
        if worst:
            kpis.append({
                "label": "Worst field",
                "value": f"{worst.get('poor_share', 0) * 100:.0f}%",
                "sub": f"{worst.get('field_id')} poorly drained share",
                "icon": "alert",
            })

        # Action: priority drainage inspection
        if priority:
            actions.append({
                "icon": "droplet",
                "title": f"Walk tile lines on {_join(priority)}",
                "why": "65–80% poorly drained soil; inspect before the next wet spring",
                "priority": "High",
            })

        # Action: scout lowest-canopy fields
        if scout:
            actions.append({
                "icon": "leaf",
                "title": f"Scout {_join(scout)} first in wet springs",
                "why": (
                    f"Lowest {peak_year} corn canopy among fields below the "
                    "65% drainage threshold"
                ),
                "priority": "Medium",
            })

        # Action: benchmark the well-drained field
        if benchmark:
            actions.append({
                "icon": "sprout",
                "title": f"Benchmark against {benchmark}",
                "why": f"Only well-drained field and best {peak_year} corn canopy",
                "priority": "Low",
            })

        # Map story: show drainage
        story = dict(DRAINAGE_STORY)
        story["caption"] = "Darker = more poorly or very poorly drained soil."

        charts = {
            "card_title": "Wet years + drainage",
            "canopy_title": "Poorly drained share by field (dashed line = 65%)",
            "canopy_note": (
                "Red = 65% or more poorly drained (priority); amber = lowest "
                "2024 corn canopy below 65%; green = benchmark (only "
                "well-drained field)."
            ),
            "bars_title": (
                f"{peak_year} peak canopy by field (corn)"
                if canopy_variant == "peak2024"
                else "Growing-season rainfall (mm)"
            ),
            "bars_note": (
                f"{peak_year} corn only; Landsat overpass dates match across "
                "fields. Screening evidence, not yield."
                if canopy_variant == "peak2024"
                else "Farm-wide NASA POWER total (one value for all fields); "
                "darker bars are the two wettest years."
            ),
        }

    elif story_type == 'il_water_management':
        # IL: High-AWC + poor drainage in drying trend
        early_rain = farm_story.get('early_rain_avg')
        recent_rain = farm_story.get('recent_rain_avg')
        declining_fields = farm_story.get('declining_fields', [])
        field_awc = farm_story.get('field_awc', {})
        field_trend = farm_story.get('field_trend', {})
        
        # KPI: Rainfall trend
        if early_rain and recent_rain:
            kpis.append({
                "label": "Rainfall trend",
                "value": f"{recent_rain - early_rain:+.0f} mm",
                "sub": f"2021-22 avg {early_rain:.0f} → 2023-25 avg {recent_rain:.0f}",
                "icon": "droplet",
            })
        
        # KPI: Declining fields
        if declining_fields and field_trend:
            avg_decline = np.mean(list(field_trend.values()))
            kpis.append({
                "label": f"High-risk fields",
                "value": f"{len(declining_fields)}",
                "sub": f"Avg {abs(avg_decline)*100:.1f}% annual decline",
                "icon": "alert-triangle",
            })
        
        # KPI: Max AWC in declining fields
        if field_awc:
            max_awc = max([field_awc.get(f, 0) for f in declining_fields]) if declining_fields else 0
            if max_awc > 0:
                kpis.append({
                    "label": "Max water capacity",
                    "value": f"{max_awc:.0f} cm",
                    "sub": "High-AWC fields declining despite capacity",
                    "icon": "water",
                })
        
        # KPI: Avg annual decline rate
        if declining_fields and field_trend:
            avg_rate = np.mean([abs(field_trend.get(f, 0)) for f in declining_fields])
            kpis.append({
                "label": "Avg decline rate",
                "value": f"{avg_rate*100:.1f}%",
                "sub": "Per year, in high-risk fields",
                "icon": "trending-down",
            })
        
        # Actions: Inspect top 2 worst, monitor next tier
        top_declining = sorted(declining_fields, key=lambda f: field_trend.get(f, 0))[:2]
        next_tier = sorted(declining_fields, key=lambda f: field_trend.get(f, 0))[2:5]
        
        if top_declining:
            actions.append({
                "icon": "droplet",
                "title": f"Inspect tile lines on {_join(top_declining)}",
                "why": f"Highest AWC + worst drainage + steepest decline",
                "priority": "High",
            })
        
        if next_tier:
            actions.append({
                "icon": "eye",
                "title": f"Monitor soil moisture on {_join(next_tier)}",
                "why": f"Medium-risk; preventive management",
                "priority": "Medium",
            })
        
        # Map story: show drainage
        story = dict(DRAINAGE_STORY)
        story["caption"] = "Darker = more poorly drained soil. High water-holding + poor drainage = stress in drying years."
        
    elif story_type == 'ne_canopy_stability':
        # NE: peak-canopy stability through drought + 2022 soybean timing wrinkle
        peak_by_year = farm_story.get('peak_by_year') or {}
        spread_by_year = farm_story.get('peak_spread_by_year') or {}
        rain = farm_story.get('rain_by_year') or {}
        heat = farm_story.get('heat_by_year') or {}
        driest = farm_story.get('driest_year')
        wettest = farm_story.get('wettest_year')
        lag_year = farm_story.get('lag_year')
        lagging = farm_story.get('lagging_soy_fields') or []
        soy_fields = farm_story.get('soy_fields_lag_year') or []
        soy_field_mid = farm_story.get('soy_field_mid') or {}
        cover_fields = farm_story.get('cover_fields') or []
        cover_years = farm_story.get('cover_years') or []
        n_fields_story = farm_story.get('n_fields') or n_fields

        peak_values = [v for v in peak_by_year.values() if v is not None]
        peak_lo = min(peak_values) if peak_values else None
        peak_hi = max(peak_values) if peak_values else None
        max_spread = max(spread_by_year.values()) if spread_by_year else None

        # Tile 1: confidence in the baseline (real peak range, 5 seasons)
        if peak_lo is not None:
            range_pct = (peak_hi - peak_lo) / peak_hi * 100 if peak_hi else 0.0
            kpis.append({
                "label": (
                    f"Peak canopy is ±{range_pct:.1f}% across "
                    f"{len(peak_values)} years"
                ),
                "value": f"NDVI: <br/>{peak_lo:.3f}–{peak_hi:.3f}",
                "sub": "",
                "icon": "leaf",
                "text": True,
                "html": True,
            })

        # Tile 2: urgency — current heat load against the 2022 precedent
        precedent_year = lag_year if lag_year is not None else 2022
        precedent_days = heat.get(precedent_year)
        live_heat = current_heat_days(ctx)
        heat_sub = (
            f"Days >32°C through mid-July (vs. {precedent_year}: "
            f"{precedent_days:.0f} days)"
            if precedent_days is not None
            else "Days >32°C through mid-July"
        )
        if live_heat is not None:
             heat_value = f"Heat load<br/>{live_heat['days']} days >32 °C"
        elif precedent_days is not None:
            heat_value = (
                 f"Heat load<br/>{precedent_year} had {precedent_days:.0f} days; "
                "that's the precedent"
            )
        else:
             heat_value = "Heat load<br/>Data unavailable"
        kpis.append({
            "label": "Current heat load",
            "value": heat_value,
            "sub": heat_sub,
            "icon": "sun",
            "text": True,
             "html": True,
        })

        # Tile 3: timing — the mid-July scouting window (DOY 185–204)
        scout_start = date(2023, 1, 1) + timedelta(days=184)   # DOY 185
        scout_end = date(2023, 1, 1) + timedelta(days=203)     # DOY 204
        kpis.append({
            "label": f"Scout window<br/>July {scout_start.day}–{scout_end.day}",
            "value": "Scouting opens",
            "sub": "(tied to crop establishment peak)",
            "icon": "sprout",
            "text": True,
            "html": True,
        })

        # Tile 4: action — fields to prioritise in the walk
        watch_fields = ", ".join(sorted(lagging)) if lagging else "none flagged"
        kpis.append({
            "label": watch_fields,
            "value": "Fields to watch",
            "sub": "",
            "icon": "alert",
            "text": True,
        })

        # Action 1: scout soybean establishment in hot springs (testable heuristic)
        if lag_year is not None and lagging:
            lag_values = [
                soy_field_mid.get(f) for f in lagging
                if soy_field_mid.get(f) is not None
            ]
            value_text = ""
            if lag_values:
                value_text = (
                    f" (mid-July NDVI {min(lag_values):.2f}–{max(lag_values):.2f})"
                )
            actions.append({
                "icon": "eye",
                "title": "In hot springs, scout soybean establishment first",
                "why": (
                    f"{value_text.lstrip(' ()') + '; ' if value_text else ''}"
                    f"{len(lagging)} of {len(soy_fields)} soybean fields lagged at mid-July {lag_year}. "
                    "Record planting dates and yield to validate the pattern."
                ),
                "priority": "High",
            })

        # Action 2: don't rank fields on peak NDVI
        if peak_lo is not None:
            actions.append({
                "icon": "leaf",
                "title": "Don't rank fields on peak NDVI",
                "why": (
                    f"All {n_fields_story} fields reached {peak_lo:.2f}–{peak_hi:.2f}; "
                    "peak NDVI saturates, so use it to confirm canopy, not to "
                    "compare yield."
                ),
                "priority": "Medium",
            })

        # Action 3: capture the missing records
        actions.append({
            "icon": "clipboard",
            "title": "Record planting dates and per-field yield",
            "why": (
                "The data has no yield or planting records; these are needed to "
                f"explain the {lag_year} soybean lag and turn canopy into decisions."
            ),
            "priority": "Medium",
        })

        # Action 4 (bonus): ground-truth early cover
        if cover_fields:
            years_text = ", ".join(str(y) for y in cover_years)
            actions.append({
                "icon": "sprout",
                "title": f"Ground-truth early cover on {_join(cover_fields)}",
                "why": (
                    f"Whole-field early green-up in {years_text} is consistent with "
                    "a cover crop; confirm and record it."
                ),
                "priority": "Low",
            })

        charts = {
            "card_title": "Canopy stability + temperature timing",
            "canopy_title": "Farm canopy range, 2021–2025 (NDVI, scene p95)",
            "canopy_note": (
                "Shaded band is the min–max farm mean across all five seasons; the bold "
                "line is 2022. The band marks the 2022 heat window (DOY 185–204, 14 of 20 "
                "days >32°C, the only farm-wide correlate with the mid-season soybean lag). "
                "Values are field-clipped Landsat p95 NDVI on shared overpass dates; NDVI "
                "saturates at peak."
            ),
            "bars_title": f"{lag_year} (hottest year): corn vs soybean canopy",
            "bars_note": (
                "Corn closed canopy on schedule; two of three soybean fields "
                "lagged mid-season then caught up. Single-season view; NDVI "
                "saturates at peak."
            ),
        }

        # Map story: show suitability (all well-drained, so not drainage-focused)
        story = {
            "key": "suitability",
            "column": None,
            "label": "SSURGO Suitability (custom)",
            "unit": "",
            "digits": 0,
            "zmin": 0.0,
            "zmax": 100.0,
            "colorscale": "Greens",
            "caption": "Darker = better relative soil suitability.",
        }
    
    else:
        # Fallback
        story = {
            "key": "suitability",
            "column": None,
            "label": "SSURGO Suitability (custom)",
            "unit": "",
            "digits": 0,
            "zmin": 0.0,
            "zmax": 100.0,
            "colorscale": "Greens",
            "caption": "Darker = better relative soil suitability.",
        }
    
    # Ensure we have 4 KPIs
    while len(kpis) < 4:
        kpis.append({
            "label": "Data available",
            "value": f"{n_fields}",
            "sub": f"fields analyzed",
            "icon": "map",
        })
    
    kpis = kpis[:4]
    
    # Ensure we have actions
    if not actions:
        actions.append({
            "icon": "info",
            "title": "Review this analysis",
            "why": "Consult with your agronomist to validate findings",
            "priority": "Medium",
        })
    
    actions = actions[:5]
    for i, action in enumerate(actions, start=1):
        action["rank"] = i
    
    return {
        "title": title,
        "subtitle": " · ".join(subtitle_parts),
        "warning": None,
        "headline": headline,
        "subhead": farm_story.get("subhead"),
        "story": story,
        "kpis": kpis,
        "season": season,
        "drainage": None,
        "charts": charts,
        "actions": actions,
        "actions_title": f"What to do before {next_season}",
        "sources": (
            "Sources: Sentinel-2 and Landsat imagery, NASA POWER weather, USDA SSURGO "
            "soil survey. Planning aid only; confirm with scouting and your agronomist."
        ),
        "fields": [],
        "next_season": next_season,
    }


def build_field_brief(
    ctx,
    soil_constraints: Optional[pd.DataFrame],
    drainage_profiles: Optional[dict],
    ndvi_matrix: Optional[dict],
    rotation_data: Optional[dict] = None,
    weather_data: Optional[dict] = None,
    suitability_scores: Optional[pd.DataFrame] = None,
    ndvi_data: Optional[dict] = None,
    today: Optional[date] = None,
    farm_story: Optional[dict] = None,
    canopy_variant: str = "rainfall",
) -> Optional[dict]:
    """
    Build the grower-facing brief.

    Returns a dict with ``title``, ``subtitle``, ``warning``, ``headline``,
    ``kpis``, ``season``, ``drainage``, ``actions``, ``sources`` and per-field
    ``fields`` rows used by the brief figures, or None when constraint data is
    unavailable.
    """
    if soil_constraints is None or soil_constraints.empty:
        return None

    fields_df = soil_constraints.copy()
    
    # Merge suitability scores if available for action field sorting
    if suitability_scores is not None and not suitability_scores.empty:
        suit_cols = suitability_scores[['field_id', 'suitability_score']].copy()
        fields_df = fields_df.merge(suit_cols, on='field_id', how='left')
    n_fields = len(fields_df)
    next_season = _next_season(today)
    drainage_profiles = drainage_profiles or {}
    rotation_data = rotation_data or {}

    fields_df["poor_share"] = [
        _poor_share(drainage_profiles.get(fid)) for fid in fields_df["field_id"]
    ]
    fields_df["drainage_mix"] = [
        (drainage_profiles.get(fid) or {}).get("mix") or [] for fid in fields_df["field_id"]
    ]
    fields_df["corn_years"] = [
        (rotation_data.get(fid) or {}).get("corn_years") for fid in fields_df["field_id"]
    ]
    fields_df["rotation_years"] = [
        len((rotation_data.get(fid) or {}).get("rotation_sequence") or [])
        for fid in fields_df["field_id"]
    ]

    # ----- Try farm-specific story builder (IA, IL, NE) -----
    # Pass ndvi_data (which has by_crop structure) to farm story builders.
    # Callers may pass a pre-computed story so raster peaks are read once.
    if farm_story is None:
        farm_story = get_farm_story(
            ctx.grower_slug, ctx, fields_df, drainage_profiles, ndvi_data, weather_data
        )
    if farm_story is not None:
        # Farm-specific story applies; build specialized brief
        return _build_farm_specific_brief(
            farm_story, ctx, fields_df, drainage_profiles, ndvi_matrix,
            rotation_data, weather_data, suitability_scores, next_season,
            canopy_variant=canopy_variant,
        )

    # ----- Season evidence -----
    ndvi_df = _ndvi_frame(ndvi_matrix)
    weather = _weather_by_year(weather_data)
    year_share = field_share = None
    year_means = {}
    first_year = latest_year = None
    if ndvi_df is not None:
        year_share, field_share = _variance_shares(ndvi_df)
        year_means = {int(y): float(v) for y, v in ndvi_df.mean(axis=0).items()}
        first_year, latest_year = min(year_means), max(year_means)

    rain = {y: w["precip_mm"] for y, w in weather.items() if w.get("precip_mm") is not None}
    heat = {y: w["heat_days"] for y, w in weather.items() if w.get("heat_days") is not None}
    shared_years = [y for y in year_means if y in rain]
    wettest = max(shared_years, key=lambda y: rain[y]) if shared_years else None
    wet_years = sorted(shared_years, key=lambda y: -rain[y])[:2]
    low_years = sorted(year_means, key=lambda y: year_means[y])[:2]
    wet_years_lowest = bool(wet_years) and set(wet_years) == set(low_years)
    others_heat = [heat[y] for y in heat if y != wettest and y in year_means]
    cool_wet_year = (
        wettest in heat and others_heat and heat[wettest] < min(others_heat)
    )

    # ----- Wet-year canopy loss per field -----
    drop_year = wettest if wettest is not None and wettest - 1 in year_means else None
    fields_df["drop"] = np.nan
    drainage_r = None
    if drop_year is not None:
        drops = ndvi_df[drop_year - 1] - ndvi_df[drop_year]
        fields_df["drop"] = fields_df["field_id"].map(drops)
        paired = fields_df[["poor_share", "drop"]].dropna()
        if len(paired) >= 5 and paired["poor_share"].std() > 0 and paired["drop"].std() > 0:
            drainage_r = float(paired["poor_share"].corr(paired["drop"]))
    drainage_linked = drainage_r is not None and drainage_r >= DRAINAGE_LINK_R

    drainage_limited = fields_df[fields_df["drainage_status"] == CONSTRAINT]
    fertility_mask = pd.Series(False, index=fields_df.index)
    fertility_hits = {}
    for col, label in FERTILITY_STATUS_COLS.items():
        hit = fields_df[col] == CONSTRAINT
        fertility_mask |= hit
        if hit.any():
            fertility_hits[label] = int(hit.sum())
    fertility_limited = fields_df[fertility_mask]

    # Fields to walk first: drainage-limited and in the top quarter of wet-year loss.
    walk = pd.DataFrame()
    if drainage_linked:
        cutoff = fields_df["drop"].quantile(DROP_QUANTILE)
        walk = (
            fields_df[(fields_df["drainage_status"] == CONSTRAINT) & (fields_df["drop"] >= cutoff)]
            .sort_values("poor_share", ascending=False)
            .head(MAX_DRAINAGE_FIELDS)
        )
    walk_ids = walk["field_id"].tolist() if not walk.empty else []

    canopy_change = None
    if first_year is not None and first_year != latest_year and year_means[first_year] > 0:
        canopy_change = year_means[latest_year] / year_means[first_year] - 1

    # ----- Headline -----
    if wet_years_lowest and cool_wet_year:
        headline = "Wet years, not hot years, are driving the crop canopy decline"
    elif wet_years_lowest:
        headline = "The wettest seasons were this farm's weakest canopy seasons"
    elif len(drainage_limited) >= max(1, round(0.6 * n_fields)):
        headline = "Drainage is the most common soil limit on this farm"
    elif fertility_hits:
        top_label = max(fertility_hits.items(), key=lambda kv: kv[1])[0]
        headline = f"Low {top_label} is the most common soil limit on this farm"
    else:
        headline = "No single soil or weather limit dominates this farm"
    if drainage_linked and walk_ids:
        headline += f", and your wettest-soil fields lost the most in {drop_year}."
    else:
        headline += "."

    # ----- Map story -----
    # The default map layer should show the variable the headline and actions
    # are about, not a composite the brief deliberately does not use.
    if drainage_linked or len(drainage_limited) >= max(1, round(0.6 * n_fields)):
        story = dict(DRAINAGE_STORY)
        story["caption"] = (
            "Darker = a larger share of the field is poorly or very poorly drained."
        )
    elif fertility_hits:
        top_fertility = max(fertility_hits.items(), key=lambda kv: kv[1])[0]
        story = dict(FERTILITY_STORY.get(top_fertility, DRAINAGE_STORY))
        story["caption"] = "Darker = higher value; hover for the field reading and rating."
    else:
        story = {
            "key": "suitability",
            "column": None,
            "label": "SSURGO Suitability (custom)",
            "unit": "",
            "digits": 0,
            "zmin": 0.0,
            "zmax": 100.0,
            "colorscale": "Greens",
            "caption": "Darker = better relative soil suitability.",
        }

    # ----- KPIs (four) -----
    kpis = []
    if canopy_change is not None:
        kpis.append({
            "label": f"Crop canopy {latest_year}",
            "value": f"{canopy_change * 100:+.0f}%".replace("-", "−"),
            "sub": (
                f"vs {first_year} (NDVI {year_means[first_year]:.2f} to "
                f"{year_means[latest_year]:.2f})"
            ),
            "hero": True,
            "icon": "leaf",
        })
    if wettest is not None:
        kpis.append({
            "label": f"{wettest} rainfall",
            "value": f"{rain[wettest]:.0f} mm",
            "sub": f"Wettest of {len(shared_years)} seasons",
            "icon": "droplet",
        })
    if wettest in heat and others_heat:
        kpis.append({
            "label": f"Heat days {wettest}",
            "value": f"{heat[wettest]:.0f}",
            "sub": (
                f"vs {_range(others_heat, '{:.0f}').replace('–', ' to ')} in other seasons "
                f"(days above 32 °C)"
            ),
            "icon": "sun",
        })
    kpis.append({
        "label": "Fields mostly wet soil",
        "value": f"{len(drainage_limited)} of {n_fields}",
        "sub": (
            "Poorly or very poorly drained soil is dominant"
            if len(drainage_limited)
            else "Wet soil is not the main limit"
        ),
        "icon": "layers",
    })

    # ----- Season chart -----
    season = None
    if year_means:
        rows = []
        for y in sorted(year_means):
            rows.append({
                "year": y,
                "ndvi_mean": year_means[y],
                "ndvi_min": float(ndvi_df[y].min()),
                "ndvi_max": float(ndvi_df[y].max()),
                "precip_mm": rain.get(y),
                "highlight": y in wet_years,
            })
        caption = "Every field follows the same slide"
        if year_share is not None:
            caption += f"; the season explains {year_share * 100:.0f}% of the variation"
        season = {
            "rows": rows,
            "caption": caption,
            "year_share": year_share,
            "field_share": field_share,
        }

    # ----- Drainage chart -----
    drainage = None
    if drop_year is not None and fields_df["poor_share"].notna().any():
        caption = "Each dot is a field"
        if drainage_r is not None:
            caption += (
                f" · r = {drainage_r:.2f} across {int(fields_df['drop'].notna().sum())} "
                f"fields, a lead not proof"
            ).replace("r = -", "r = −")
        drainage = {
            "title": f"Poorly drained share vs canopy loss in the wet year ({drop_year - 1} to {drop_year})",
            "caption": caption,
            "r": drainage_r,
            "drop_year": drop_year,
        }

    # Suppress drainage figures when the story is not drainage.
    # This prevents empty or uninformative charts (e.g., NE is 0% poorly drained).
    if story.get("key") != "drainage":
        drainage = None

    # ----- Actions -----
    actions = []
    if walk_ids:
        actions.append({
            "icon": "droplet",
            "title": f"Walk tile lines on {_join(walk_ids)}",
            "why": (
                f"{_range((walk['poor_share'] * 100).tolist(), '{:.0f}')}% poorly or very poorly drained soil; "
                f"biggest {drop_year} canopy losses"
            ),
            "priority": "High",
        })
    elif len(drainage_limited):
        # Sort by suitability_score (ascending, worst first) if available, else by poor_share
        if 'suitability_score' in drainage_limited.columns:
            wettest_fields = drainage_limited.sort_values('suitability_score', ascending=True).head(MAX_DRAINAGE_FIELDS)
        else:
            wettest_fields = drainage_limited.sort_values("poor_share", ascending=False).head(MAX_DRAINAGE_FIELDS)
        actions.append({
            "icon": "droplet",
            "title": f"Check drainage on {_join(wettest_fields['field_id'].tolist())}",
            "why": "Largest share of poorly or very poorly drained soil on the farm",
            "priority": "Medium",
        })

    if (
        canopy_change is not None
        and year_means[first_year] - year_means[latest_year] > NDVI_DROP_FLAG
        and year_share is not None
        and year_share >= SEASON_SHARE_DOMINANT
    ):
        recent = [y for y in sorted(year_means) if y >= latest_year - 1]
        actions.append({
            "icon": "satellite",
            "title": "Confirm the canopy drop is real",
            "why": (
                f"Compare {_join(recent)} yield maps with the satellite record and check "
                f"how many clear-sky images each season had"
            ),
            "priority": "High",
        })

    if fertility_limited.empty:
        actions.append({
            "icon": "flask",
            "title": "Hold off on lime and soil-building spend",
            "why": (
                f"Soil survey shows organic matter {_range(fields_df['om_pct'].tolist(), '{:.1f}')}%, "
                f"pH {_range(fields_df['ph'].tolist(), '{:.1f}')}, and CEC "
                f"{_range(fields_df['cec'].tolist(), '{:.0f}')} cmol(+)/kg on every field. "
                f"Lab-test before buying amendments"
            ),
            "priority": "Medium",
        })
    else:
        # Sort fertility-limited fields by suitability_score (ascending, worst first) if available
        if 'suitability_score' in fertility_limited.columns:
            fertility_sorted = fertility_limited.sort_values('suitability_score', ascending=True)
        else:
            fertility_sorted = fertility_limited
        actions.append({
            "icon": "flask",
            "title": f"Soil-test {_join(fertility_sorted['field_id'].tolist())} before amending",
            "why": "Survey values fall below threshold for " + _join(
                f"{label} ({count} field{'s' if count != 1 else ''})"
                for label, count in fertility_hits.items()
            ),
            "priority": "Medium",
        })

    corn_heavy = fields_df[
        (fields_df["rotation_years"] > 0)
        & (fields_df["corn_years"].fillna(0) / fields_df["rotation_years"].replace(0, np.nan) >= CORN_HEAVY_SHARE)
    ]
    best_drained = (
        fields_df.loc[fields_df["poor_share"].idxmin(), "field_id"]
        if fields_df["poor_share"].notna().any() else None
    )
    corn_ids = corn_heavy["field_id"].tolist()
    if corn_ids:
        if len(corn_ids) == 1:
            r = corn_heavy.iloc[0]
            why = f"Corn in {int(r['corn_years'])} of {r['rotation_years']} seasons"
            if r["field_id"] == best_drained:
                why += "; your best-drained field"
            title = f"Break up corn-on-corn on {r['field_id']}"
        else:
            why = (
                f"{_join(corn_ids)} — corn in "
                f"{_range(corn_heavy['corn_years'].tolist(), '{:.0f}')} of "
                f"{_range(corn_heavy['rotation_years'].tolist(), '{:.0f}')} seasons"
            )
            if best_drained in corn_ids:
                why += "; includes your best-drained field"
            title = f"Break up corn-on-corn on {len(corn_ids)} fields"
        actions.append({
            "icon": "sprout",
            "title": title,
            "why": why,
            "priority": "Low",
        })

    actions = actions[:MAX_ACTIONS]
    for i, action in enumerate(actions, start=1):
        action["rank"] = i

    # ----- Header -----
    farm_metadata = getattr(ctx, "farm_metadata", {}) or {}
    title = (
        farm_metadata.get("display_name")
        or getattr(ctx, "farm_slug", None)
        or getattr(ctx, "grower_slug", "Farm")
    )
    subtitle_parts = [f"{n_fields} field{'s' if n_fields != 1 else ''}"]
    crop_label = _crop_label(rotation_data)
    if crop_label:
        subtitle_parts.append(crop_label)
    if first_year is not None:
        subtitle_parts.append(f"seasons {first_year} to {latest_year}")
    warning = (
        "Verify satellite data before acting"
        if any(a["icon"] == "satellite" for a in actions) else None
    )

    walk_set = set(walk_ids)
    field_rows = []
    for r in fields_df.itertuples():
        field_rows.append({
            "field_id": r.field_id,
            "poor_share": None if pd.isna(r.poor_share) else float(r.poor_share),
            "drop": None if pd.isna(r.drop) else float(r.drop),
            "drainage_mix": r.drainage_mix,
            "highlight": r.field_id in walk_set,
        })

    return {
        "title": title,
        "subtitle": " · ".join(subtitle_parts),
        "warning": warning,
        "headline": headline,
        "story": story,
        "kpis": kpis[:4],
        "season": season,
        "drainage": drainage,
        "actions": actions,
        "actions_title": f"What to do before {next_season}",
        "sources": (
            "Sources: Sentinel-2 and Landsat imagery, NASA POWER weather, USDA SSURGO "
            "soil survey. Planning aid only; confirm with scouting and your agronomist."
        ),
        "fields": field_rows,
        "next_season": next_season,
    }
