"""
Farm-specific story builders for IA, IL, NE growers.

These add targeted narratives based on data-backed patterns discovered in EDA:
- IA: Drainage-canopy loss correlation in wet years
- IL: Water management crisis (high-AWC + poor drainage in drying trend)
- NE: Soybean wet-sensitivity

Each story builder returns either None (use default logic) or a dict with
farm-specific headline, KPIs, actions, and optional figures.
"""

from __future__ import annotations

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


def build_ia_story(
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    IA Story: Drainage-canopy loss correlation in wet years.
    
    Data: 2024 (wettest, 826mm) → canopy stress in poorly drained fields
          ia-r1-2, ia-r1-4 (poorly drained): -0.063 to -0.070 NDVI loss
          ia-r1-1 (well drained): -0.028 NDVI loss
    
    Uses drainage_status from constraints column to identify poorly-drained fields.
    """
    if not fields_df.shape[0] or not weather_data or not ndvi_data:
        return None
    
    # Require drainage_status column to identify constraints
    if 'drainage_status' not in fields_df.columns:
        return None
    
    weather = _extract_weather_by_year(weather_data)
    if not weather:
        return None
    
    # Find wettest year
    precip_by_year = {y: w.get('precip_mm') for y, w in weather.items() if w.get('precip_mm')}
    if not precip_by_year:
        return None
    
    wettest_year = max(precip_by_year, key=precip_by_year.get)
    wettest_precip = precip_by_year[wettest_year]
    
    # Extract NDVI by crop year
    ndvi_by_crop_year = _extract_ndvi_by_crop_year(ndvi_data)
    
    # Find canopy drops from year before to wettest year
    if wettest_year - 1 not in ndvi_by_crop_year or wettest_year not in ndvi_by_crop_year:
        return None
    
    # Build field-level drop data
    field_drops = {}
    for field_id in fields_df['field_id']:
        ndvi_info = ndvi_data.get(field_id, {})
        if 'by_crop' in ndvi_info:
            by_crop = ndvi_info['by_crop']
            prev_ndvi = []
            curr_ndvi = []
            
            for crop in ['corn', 'soybean']:
                if crop in by_crop:
                    data = by_crop[crop]
                    mean_ndvi = data.get('mean_ndvi')
                    years = data.get('years', [])
                    if mean_ndvi and wettest_year - 1 in years:
                        prev_ndvi.append(mean_ndvi)
                    if mean_ndvi and wettest_year in years:
                        curr_ndvi.append(mean_ndvi)
            
            if prev_ndvi and curr_ndvi:
                drop = np.mean(prev_ndvi) - np.mean(curr_ndvi)
                field_drops[field_id] = drop
    
    if not field_drops:
        return None
    
    # Identify biggest losers and check if they're drainage-constrained
    sorted_drops = sorted(field_drops.items(), key=lambda x: -x[1])
    top_losers = sorted_drops[:3]
    
    # Check drainage status from constraints
    drainage_limited = fields_df[fields_df['drainage_status'] == 'constraint']
    drainage_limited_ids = set(drainage_limited['field_id'])
    
    poorly_drained_losers = [
        fid for fid, drop in top_losers
        if fid in drainage_limited_ids
    ]
    
    if len(poorly_drained_losers) < 2:
        return None  # Pattern not strong enough
    
    headline = (
        f"Drainage-canopy loss in wet {wettest_year}: your poorly-drained fields "
        f"({', '.join(poorly_drained_losers[:2])}) lost the most canopy "
        f"({abs(field_drops[poorly_drained_losers[0]]):.1%} and {abs(field_drops[poorly_drained_losers[1]]):.1%})."
    )
    
    return {
        'headline': headline,
        'story_type': 'ia_drainage',
        'wettest_year': wettest_year,
        'wettest_precip': wettest_precip,
        'top_losers': poorly_drained_losers[:2],
        'field_drops': field_drops,
        'drainage_limited': drainage_limited_ids,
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


def build_ne_story(
    ctx,
    fields_df: pd.DataFrame,
    drainage_profiles: dict,
    ndvi_data: dict,
    weather_data: dict,
) -> dict | None:
    """
    NE Story: Soybean wet-sensitivity.
    
    Data: 2025 extreme wet year (736 mm, record high)
          Soybean NDVI crashed to 0.352 vs Corn 0.418 (6.6% loss)
          Fields in soybean rotation (ne-r1, r3, r5, r8) showed declines
    """
    if not weather_data or not ndvi_data:
        return None
    
    weather = _extract_weather_by_year(weather_data)
    if not weather:
        return None
    
    # Find wettest year
    precip_by_year = {y: w.get('precip_mm') for y, w in weather.items() if w.get('precip_mm')}
    if not precip_by_year:
        return None
    
    wettest_year = max(precip_by_year, key=precip_by_year.get)
    wettest_precip = precip_by_year[wettest_year]
    
    # Get NDVI by crop
    ndvi_by_crop_year = _extract_ndvi_by_crop_year(ndvi_data)
    
    if wettest_year not in ndvi_by_crop_year:
        return None
    
    corn_ndvi = np.mean(ndvi_by_crop_year[wettest_year].get('corn', []))
    soy_ndvi = np.mean(ndvi_by_crop_year[wettest_year].get('soybean', []))
    
    # Soybean must underperform significantly
    if np.isnan(corn_ndvi) or np.isnan(soy_ndvi) or corn_ndvi <= soy_ndvi:
        return None
    
    soy_loss_pct = (corn_ndvi - soy_ndvi) / corn_ndvi * 100
    
    if soy_loss_pct < 5:  # Threshold: >5% loss to be significant
        return None
    
    # Find fields in soybean rotation in wettest year
    soy_fields = []
    for field_id in fields_df['field_id']:
        ndvi_info = ndvi_data.get(field_id, {})
        if 'by_crop' in ndvi_info and 'soybean' in ndvi_info['by_crop']:
            soy_data = ndvi_info['by_crop']['soybean']
            years = soy_data.get('years', [])
            if wettest_year in years:
                soy_fields.append(field_id)
    
    headline = (
        f"Soybean crashed in {wettest_year} extreme wet year ({wettest_precip:.0f} mm): "
        f"NDVI {soy_ndvi:.3f} vs corn {corn_ndvi:.3f}. "
        f"Fields {', '.join(soy_fields[:4])} need careful 2026 rotation planning."
    )
    
    return {
        'headline': headline,
        'story_type': 'ne_soybean_wet',
        'wettest_year': wettest_year,
        'wettest_precip': wettest_precip,
        'corn_ndvi': corn_ndvi,
        'soy_ndvi': soy_ndvi,
        'soy_loss_pct': soy_loss_pct,
        'soy_fields': soy_fields,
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
