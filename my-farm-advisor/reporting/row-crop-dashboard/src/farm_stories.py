"""
Farm-specific story builders for IA, IL, NE growers.

These add targeted narratives based on data-backed patterns discovered in EDA:
- IA: Wet-year shift against a farm-wide drainage constraint
- IL: Water management crisis (high-AWC + poor drainage in drying trend)
- NE: Peak-canopy stability through drought, with a 2022 soybean timing wrinkle

Each story builder returns either None (use default logic) or a dict with
farm-specific headline, KPIs, actions, and optional figures.
"""

from __future__ import annotations

import glob
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from constraints import CONSTRAINT
from data_loader import poor_share_strict


def _extract_ndvi_by_crop_year(ndvi_data: dict) -> dict:
    """
    Extract {year: {crop: [ndvi_values]}} from NDVI data structure.
    """
    ndvi_by_crop_year = {}
    for field_id, ndvi_info in (ndvi_data or {}).items():
        if 'by_crop' in ndvi_info:
            by_crop = ndvi_info['by_crop']
            for crop in ['corn', 'soybean']:
                if crop in by_crop:
                    data = by_crop[crop]
                    mean_ndvi = data.get('mean_ndvi')
                    years = data.get('years', [])
                    if mean_ndvi and years:
                        for year in years:
                            if year not in ndvi_by_crop_year:
                                ndvi_by_crop_year[year] = {}
                            if crop not in ndvi_by_crop_year[year]:
                                ndvi_by_crop_year[year][crop] = []
                            ndvi_by_crop_year[year][crop].append(mean_ndvi)
    return ndvi_by_crop_year


def _extract_weather_by_year(weather_data: dict) -> dict:
    """Extract {year: {precip_mm, heat_days}} from weather data."""
    weather = {}
    for field_id, field_weather in (weather_data or {}).items():
        if 'by_year' in field_weather:
            for yd in field_weather['by_year']:
                year = yd.get('year')
                precip = yd.get('precip_mm')
                heat = yd.get('heat_days')
                if year:
                    if year not in weather:
                        weather[year] = {}
                    if precip:
                        weather[year]['precip_mm'] = precip
                    if heat:
                        weather[year]['heat_days'] = heat
            break
    return weather


def _crop_for_year(ndvi_data: dict, field_id: str, year: int) -> str | None:
    """Return 'corn' or 'soybean' when the field grew that crop in ``year``."""
    info = (ndvi_data or {}).get(field_id, {}) or {}
    for crop, crop_info in (info.get("by_crop") or {}).items():
        if year in (crop_info.get("years") or []):
            name = str(crop).lower()
            if "corn" in name:
                return "corn"
            if "soy" in name:
                return "soybean"
    return None


def _peak_canopy_landsat(ctx, field_ids: list, year: int) -> dict:
    """
    Per-field peak canopy for ``year`` from Landsat scenes.

    Peak canopy is the mean of each scene's 95th-percentile NDVI, averaged
    across the year's Landsat scenes. Using one sensor keeps overpass dates
    consistent between fields, so within-year comparisons are valid.
    """
    try:
        import rasterio
    except ImportError:
        return {}

    farm_fields = (
        Path(ctx.data_root) / "growers" / ctx.grower_slug / "farms"
        / ctx.farm_slug / "fields"
    )
    peaks = {}
    for field_id in field_ids:
        pattern = str(
            farm_fields / field_id / "satellite" / "landsat" / str(year)
            / "*" / "*_ndvi.tif"
        )
        scene_p95 = []
        for path in sorted(glob.glob(pattern)):
            try:
                with rasterio.open(path) as src:
                    arr = src.read(1, masked=True)
                    clean = arr.compressed()
                    clean = clean[np.isfinite(clean)]
                    if clean.size:
                        scene_p95.append(float(np.percentile(clean, 95)))
            except Exception:
                continue
        if scene_p95:
            peaks[field_id] = float(np.mean(scene_p95))
    return peaks


def build_ia_story(
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    IA Story: wet-year shift against a farm-wide drainage constraint.

    Verified facts behind the story:
      - 2024 and 2025 are the two wettest seasons (826 and 725 mm) versus
        ~515 mm average for 2021-2023.
      - 9 of 10 fields are dominated by poorly drained SSURGO components.
      - Poorly drained share ranges from 37% (ia-r1-1, the only well-drained
        field) to 80% (ia-r1-2).
      - Weather is identical across fields, so it is farm-level context only.

    Cross-year NDVI change is deliberately not used: every field swapped crop
    between 2023 and 2024 and scene windows differ by year, so year-over-year
    canopy loss would measure rotation and compositing, not wetness.

    Within 2024, Landsat overpass dates are identical across fields, so a
    single-season peak-canopy ranking is a valid screening signal.
    """
    if not fields_df.shape[0] or not weather_data:
        return None

    weather = _extract_weather_by_year(weather_data)
    rain = {
        int(y): float(w.get("precip_mm"))
        for y, w in weather.items()
        if w.get("precip_mm")
    }
    if len(rain) < 3:
        return None

    years = sorted(rain)
    wet_years = years[-2:]
    prior_years = years[:-2]
    wet_avg = float(np.mean([rain[y] for y in wet_years]))
    prior_avg = float(np.mean([rain[y] for y in prior_years]))
    shift_mm = float(round(wet_avg - prior_avg))

    field_ids = [str(f) for f in fields_df["field_id"]]
    poor = {
        fid: poor_share_strict(drainage_profiles.get(fid))
        for fid in field_ids
    }
    poor = {fid: value for fid, value in poor.items() if value is not None}
    if not poor:
        return None

    dominant = {
        fid: (drainage_profiles.get(fid) or {}).get("dominant")
        for fid in poor
    }

    peak_year = wet_years[0]
    crops = {fid: _crop_for_year(ndvi_data, fid, peak_year) for fid in poor}
    peaks = _peak_canopy_landsat(ctx, list(poor), peak_year)

    priority = sorted(
        [fid for fid, share in poor.items() if share >= 0.65],
        key=lambda fid: -poor[fid],
    )
    benchmark = min(poor, key=poor.get)
    if poor[benchmark] >= 0.40:
        benchmark = None

    corn_candidates = {
        fid: peaks[fid]
        for fid in poor
        if crops.get(fid) == "corn"
        and fid not in priority
        and fid != benchmark
        and fid in peaks
    }
    scout = sorted(corn_candidates, key=lambda fid: corn_candidates[fid])[:2]

    tier = {}
    for fid in poor:
        if fid in priority:
            tier[fid] = "High"
        elif benchmark and fid == benchmark:
            tier[fid] = "Benchmark"
        elif fid in scout:
            tier[fid] = "Medium"
        else:
            tier[fid] = "Monitor"

    poorly_classes = ("Poorly drained", "Very poorly drained")
    n_constrained = sum(1 for value in dominant.values() if value in poorly_classes)
    worst_fid = max(poor, key=poor.get)

    wet_label = f"{wet_years[0]}\u2013{str(wet_years[-1])[-2:]}"
    prior_label = f"{prior_years[0]}\u2013{str(prior_years[-1])[-2:]}"
    headline = (
        f"{n_constrained} of {len(poor)} fields sit on poorly drained soils \u2014 "
        f"and {wet_label} were your wettest years on record "
        f"({rain[wet_years[0]]:.0f} and {rain[wet_years[1]]:.0f} mm vs "
        f"~{prior_avg:.0f} mm before)."
    )

    fields_out = [
        {
            "field_id": fid,
            "poor_share": poor[fid],
            "dominant": dominant.get(fid),
            "crop_2024": crops.get(fid),
            "peak_ndvi_2024": peaks.get(fid),
            "tier": tier.get(fid, "Monitor"),
        }
        for fid in sorted(poor, key=lambda fid: -poor[fid])
    ]

    return {
        "story_type": "ia_drainage",
        "headline": headline,
        "rainfall": [
            {
                "year": y,
                "precip_mm": rain[y],
                "highlight": y in wet_years,
            }
            for y in years
        ],
        "wet_years": wet_years,
        "wet_label": wet_label,
        "prior_label": prior_label,
        "wet_avg": wet_avg,
        "prior_avg": prior_avg,
        "shift_mm": shift_mm,
        "peak_year": peak_year,
        "n_fields": len(poor),
        "n_constrained": n_constrained,
        "worst_field": {
            "field_id": worst_fid,
            "poor_share": poor[worst_fid],
        },
        "priority_fields": priority,
        "scout_fields": scout,
        "benchmark_field": benchmark,
        "fields": fields_out,
        "corn_field_count": sum(
            1 for fid in poor if crops.get(fid) == "corn" and fid in peaks
        ),
    }


def build_il_story(
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    IL Story: Water management crisis—high-AWC + poor drainage in drying trend.
    
    Data: 5 fields declining (il-r8, r7, r10, r6, r9) with:
          - Highest AWC (29–31 cm) + poorest drainage (67–92% poorly drained)
          - NDVI trend: -0.011 to -0.019 (1.1–1.9% loss)
          - Correlation: AWC vs trend r = -0.767 (high-AWC fields declining)
    
    Context: Rainfall shifted from variable (2021-22, 669 mm avg) to 
             stable drier (2023-25, 597 mm avg).
    """
    if not fields_df.shape[0] or 'awc_cm' not in fields_df.columns:
        return None
    
    weather = _extract_weather_by_year(weather_data)
    if not weather:
        return None
    
    # Compute early vs recent period average rainfall
    early_rain = [v.get('precip_mm') for y, v in weather.items() if y <= 2022 and v.get('precip_mm')]
    recent_rain = [v.get('precip_mm') for y, v in weather.items() if y >= 2023 and v.get('precip_mm')]
    
    if not early_rain or not recent_rain:
        return None
    
    early_avg = np.mean(early_rain)
    recent_avg = np.mean(recent_rain)
    
    # Extract NDVI trends
    ndvi_by_field_year = {}
    for field_id in fields_df['field_id']:
        ndvi_info = ndvi_data.get(field_id, {})
        ndvi_by_field_year[field_id] = {}
        
        if 'by_crop' in ndvi_info:
            by_crop = ndvi_info['by_crop']
            for crop in ['corn', 'soybean']:
                if crop in by_crop:
                    data = by_crop[crop]
                    mean_ndvi = data.get('mean_ndvi')
                    years = data.get('years', [])
                    if mean_ndvi and years:
                        for year in years:
                            ndvi_by_field_year[field_id][year] = mean_ndvi
    
    # Compute trends
    field_trends = {}
    for field_id, year_ndvi in ndvi_by_field_year.items():
        early_vals = [v for y, v in year_ndvi.items() if y <= 2022]
        recent_vals = [v for y, v in year_ndvi.items() if y >= 2023]
        
        if early_vals and recent_vals:
            trend = np.mean(recent_vals) - np.mean(early_vals)
            field_trends[field_id] = trend
    
    if not field_trends:
        return None
    
    # Find declining fields with high AWC
    fields_df['ndvi_trend'] = fields_df['field_id'].map(field_trends)
    declining = fields_df[fields_df['ndvi_trend'] < -0.01].copy()
    
    if declining.empty:
        return None
    
    high_awc_declining = declining.nlargest(5, 'awc_cm')
    
    if high_awc_declining.empty:
        return None
    
    headline = (
        f"Water stress in high-water-holding fields: {len(high_awc_declining)} fields "
        f"declining ({high_awc_declining['ndvi_trend'].min()*100:.1f}% loss) despite "
        f"high soil water capacity ({high_awc_declining['awc_cm'].max():.1f} cm AWC)."
    )
    
    return {
        'headline': headline,
        'story_type': 'il_water_management',
        'early_rain_avg': early_avg,
        'recent_rain_avg': recent_avg,
        'declining_fields': high_awc_declining['field_id'].tolist(),
        'field_awc': high_awc_declining.set_index('field_id')['awc_cm'].to_dict(),
        'field_trend': high_awc_declining.set_index('field_id')['ndvi_trend'].to_dict(),
    }


def _ne_scene_trajectory(ctx, field_ids: list, years: list) -> list:
    """
    Per-scene Landsat peak canopy (p95 NDVI) for NE fields, clipped to the field.

    Each record is ``{field_id, year, date, doy, crop, ndvi}``. The NDVI raster
    is masked to the field boundary (``rasterio.features.geometry_mask``) and to
    QA-clear pixels (QA_PIXEL bits 1-4), so values reflect the field rather than
    the surrounding margin. Returns an empty list when rasterio is unavailable.
    """
    try:
        import rasterio
        from rasterio.features import geometry_mask
        from rasterio.warp import transform_geom
    except ImportError:
        return []

    farm_fields = (
        Path(ctx.data_root) / "growers" / ctx.grower_slug / "farms"
        / ctx.farm_slug / "fields"
    )
    records = []
    for field_id in field_ids:
        crop_by_year = {}
        yearly_path = (
            farm_fields / field_id / "derived" / "summaries"
            / "ndvi_yearly_summary.json"
        )
        if yearly_path.exists():
            try:
                with open(yearly_path) as handle:
                    summary = json.load(handle)
                for row in summary.get("years", []):
                    crop_by_year[int(row.get("year"))] = row.get("crop_name")
            except (OSError, ValueError):
                pass

        geom = None
        boundary_path = farm_fields / field_id / "boundary" / "field_boundary.geojson"
        if boundary_path.exists():
            try:
                with open(boundary_path) as handle:
                    geojson = json.load(handle)
                geom = geojson["features"][0]["geometry"]
            except (OSError, ValueError, KeyError, IndexError):
                geom = None

        for year in years:
            pattern = str(
                farm_fields / field_id / "satellite" / "landsat" / str(year)
                / "*" / "*_ndvi.tif"
            )
            for path in sorted(glob.glob(pattern)):
                if "epsg4326" in Path(path).name:
                    continue
                match = re.search(r"(\d{8})", Path(path).parent.name)
                if not match:
                    continue
                date = match.group(1)
                try:
                    doy = datetime.strptime(date, "%Y%m%d").timetuple().tm_yday
                except ValueError:
                    continue
                try:
                    with rasterio.open(path) as src:
                        arr = src.read(1, masked=True).astype(float).filled(np.nan)
                        if geom is not None and src.crs is not None:
                            try:
                                projected = transform_geom("EPSG:4326", src.crs, geom)
                                inside = geometry_mask(
                                    [projected], out_shape=src.shape,
                                    transform=src.transform, invert=True,
                                )
                                arr = np.where(inside, arr, np.nan)
                            except Exception:
                                pass
                        qa_path = Path(path).parent / (
                            f"{Path(path).parent.name}_qa_pixel_epsg4326.tif"
                        )
                        if qa_path.exists():
                            try:
                                with rasterio.open(qa_path) as qsrc:
                                    qa = qsrc.read(1).astype(int)
                                if qa.shape == arr.shape:
                                    bad = ((qa & 0b11110) != 0) | (qa == 0)
                                    arr = np.where(bad, np.nan, arr)
                            except Exception:
                                pass
                        values = arr[np.isfinite(arr)]
                        if values.size == 0:
                            continue
                        records.append({
                            "field_id": field_id,
                            "year": year,
                            "date": date,
                            "doy": doy,
                            "crop": crop_by_year.get(year),
                            "ndvi": float(np.percentile(values, 95)),
                        })
                except Exception:
                    continue
    return records


def build_ne_story(
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    NE Story: peak-canopy stability through drought + a 2022 soybean timing wrinkle.

    Verified facts (field-clipped Landsat p95, QA-masked, 9 shared overpass dates/year):
      - Soils are homogeneous (well-drained Holdrege/Hord/Coly/Hobbs, ~41 cm AWC),
        so there is no soil gradient to explain field differences.
      - Peak canopy is saturated and uniform: farm mean 0.906-0.918 NDVI every
        year; peak spread across the 10 fields is <= 0.06.
      - Growing-season rain ranged 366 mm (2022) to 618 mm (2025); peak canopy
        did not respond, so the farm is buffered at the canopy level.
      - Mid-season is where fields diverge. In 2022, two of the three soybean
        fields (ne-r8, ne-r9) lagged at mid-July while corn stayed on schedule;
        both recovered to full canopy by peak.
      - ne-r7 shows whole-field early-spring green cover in 2021 and 2024,
        consistent with a cover crop; flagged for ground-truth.

    Deliberately not used: pooled per-crop NDVI (the previous NE story compared
    pooled means and produced a spurious "soybean crash"). Peak stability is a
    canopy-index result, not a yield result (NDVI saturates).
    """
    if fields_df is None or not getattr(fields_df, "shape", (0,))[0] or not weather_data:
        return None

    weather = _extract_weather_by_year(weather_data)
    rain = {
        int(y): float(w.get("precip_mm"))
        for y, w in weather.items()
        if w.get("precip_mm")
    }
    heat = {
        int(y): float(w["heat_days"])
        for y, w in weather.items()
        if w.get("heat_days") is not None
    }
    if len(rain) < 3:
        return None

    field_ids = [str(f) for f in fields_df["field_id"]]
    years = sorted(rain)
    records = _ne_scene_trajectory(ctx, field_ids, years)
    if not records:
        return None

    # Farm-mean seasonal trajectory per year (shared DOY -> mean field p95).
    by_year = {}
    for row in records:
        by_year.setdefault(row["year"], {}).setdefault(row["doy"], []).append(row["ndvi"])
    trajectories = {
        year: [
            {"doy": doy, "ndvi": float(np.mean(values))}
            for doy, values in sorted(days.items())
        ]
        for year, days in by_year.items()
    }

    # True seasonal peak per field-year (highest scene p95), then per year.
    peak_by_field_year = {}
    crop_by_field_year = {}
    for row in records:
        key = (row["field_id"], row["year"])
        peak_by_field_year[key] = max(peak_by_field_year.get(key, 0.0), row["ndvi"])
        crop_by_field_year[key] = row["crop"]
    peak_by_year = {}
    peak_spread_by_year = {}
    for year in years:
        values = [v for (fid, y), v in peak_by_field_year.items() if y == year]
        if values:
            peak_by_year[year] = float(np.mean(values))
            peak_spread_by_year[year] = float(max(values) - min(values))
    if not peak_by_year:
        return None

    driest_year = min(rain, key=rain.get)
    wettest_year = max(rain, key=rain.get)

    def midseason(field_id: str, year: int, target: int = 200):
        points = sorted(
            (row["doy"], row["ndvi"]) for row in records
            if row["field_id"] == field_id and row["year"] == year
        )
        if len(points) < 2:
            return None
        xs = [p[0] for p in points]
        if target < xs[0] or target > xs[-1]:
            return None
        return float(np.interp(target, xs, [p[1] for p in points]))

    corn_midseason = {}
    soy_midseason = {}
    for year in years:
        corn_values = []
        soy_values = []
        for fid in field_ids:
            value = midseason(fid, year)
            if value is None:
                continue
            crop = (crop_by_field_year.get((fid, year)) or "").lower()
            if "corn" in crop:
                corn_values.append(value)
            elif "soy" in crop:
                soy_values.append(value)
        if corn_values:
            corn_midseason[year] = float(np.mean(corn_values))
        if soy_values:
            soy_midseason[year] = float(np.mean(soy_values))

    # Crop lines for the drought year's secondary panel.
    lag_year = driest_year
    corn_line_by_doy = {}
    soy_lines = {}
    for row in records:
        if row["year"] != lag_year:
            continue
        crop = (row["crop"] or "").lower()
        if "corn" in crop:
            corn_line_by_doy.setdefault(row["doy"], []).append(row["ndvi"])
        elif "soy" in crop:
            soy_lines.setdefault(row["field_id"], []).append((row["doy"], row["ndvi"]))
    corn_line = [
        {"doy": doy, "ndvi": float(np.mean(values))}
        for doy, values in sorted(corn_line_by_doy.items())
    ]
    soy_line_series = {
        fid: [{"doy": doy, "ndvi": float(value)} for doy, value in sorted(points)]
        for fid, points in soy_lines.items()
    }

    soy_fields_lag_year = [
        fid for fid in field_ids
        if "soy" in (crop_by_field_year.get((fid, lag_year)) or "").lower()
    ]
    soy_field_mid = {}
    for fid in soy_fields_lag_year:
        value = midseason(fid, lag_year)
        if value is not None:
            soy_field_mid[fid] = value
    baseline_values = [
        value for year, value in soy_midseason.items() if year != lag_year
    ]
    soy_baseline = float(np.mean(baseline_values)) if baseline_values else None
    lagging_soy_fields = []
    if soy_baseline is not None:
        lagging_soy_fields = [
            fid for fid, value in soy_field_mid.items()
            if (value - soy_baseline) < -0.15
        ]

    # Early-cover detection: whole-field spring green-up far above field peers.
    early = {}
    for row in records:
        if row["doy"] <= 135:
            early.setdefault((row["year"], row["doy"]), []).append(row)
    cover_fields = set()
    cover_years = set()
    for rows in early.values():
        values = np.array([row["ndvi"] for row in rows])
        if values.size < 3:
            continue
        median = float(np.median(values))
        for row in rows:
            if row["ndvi"] > median + 0.15:
                cover_fields.add(row["field_id"])
                cover_years.add(row["year"])

    peak_values = list(peak_by_year.values())
    peak_low, peak_high = min(peak_values), max(peak_values)
    peak_range_pct = (peak_high - peak_low) / peak_high * 100 if peak_high else 0.0

    # Heat context for the highlighted season (same >32 C threshold as the band).
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}

    def _word(n: int) -> str:
        return words.get(n, str(n))

    heat_note = ""
    if heat.get(driest_year) is not None:
        hottest_year = max(heat, key=heat.get)
        if hottest_year == driest_year:
            heat_note = (
                f", the hottest on record ({heat[driest_year]:.0f} days above 32 \u00b0C)"
            )
        else:
            heat_note = f" ({heat[driest_year]:.0f} days above 32 \u00b0C)"

    headline = "Peak canopy is stable; mid-season is your scouting window."

    n_soy = len(soy_fields_lag_year)
    n_lag = len(lagging_soy_fields)
    if n_soy and n_lag:
        subhead = (
            f"In {driest_year}, {_word(n_lag)} of {_word(n_soy)} soybean fields lagged at mid-July "
            f"(possibly heat, irrigation, or planting timing). Watch for similar timing in future hot years."
        )
    else:
        subhead = (
            f"Farm-mean peak canopy held within {peak_range_pct:.1f}% every season, "
            f"even in {driest_year}{heat_note}."
        )

    return {
        "headline": headline,
        "subhead": subhead,
        "story_type": "ne_canopy_stability",
        "years": years,
        "n_fields": len(field_ids),
        "peak_by_year": peak_by_year,
        "peak_spread_by_year": peak_spread_by_year,
        "rain_by_year": rain,
        "heat_by_year": heat,
        "driest_year": driest_year,
        "wettest_year": wettest_year,
        "driest_rain": rain[driest_year],
        "wettest_rain": rain[wettest_year],
        "trajectories": trajectories,
        "corn_midseason": corn_midseason,
        "soy_midseason": soy_midseason,
        "lag_year": lag_year,
        "corn_line_lag_year": corn_line,
        "soy_lines_lag_year": soy_line_series,
        "soy_fields_lag_year": soy_fields_lag_year,
        "soy_field_mid": soy_field_mid,
        "soy_baseline": soy_baseline,
        "lagging_soy_fields": lagging_soy_fields,
        "cover_fields": sorted(cover_fields),
        "cover_years": sorted(cover_years),
        "fields": [],
    }


def get_farm_story(
    grower_slug: str,
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    Route to farm-specific story builder based on grower slug.
    
    Returns None if no farm-specific story applies (falls back to default logic).
    """
    if 'ia-' in grower_slug.lower():
        return build_ia_story(ctx, fields_df, drainage_profiles, ndvi_data, weather_data)
    elif 'il-' in grower_slug.lower():
        return build_il_story(ctx, fields_df, drainage_profiles, ndvi_data, weather_data)
    elif 'ne-' in grower_slug.lower():
        return build_ne_story(ctx, fields_df, drainage_profiles, ndvi_data, weather_data)
    
    return None
