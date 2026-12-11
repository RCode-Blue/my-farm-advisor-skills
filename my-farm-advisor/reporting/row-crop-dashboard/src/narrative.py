"""
Interpretation narrative builder for the Row Crop Intelligence dashboard.

Kept free of Flask/web dependencies so the offline build path
(`build_dashboard.py`, `export.py`) can use it without the web server.
"""

from typing import Optional
import numpy as np
import pandas as pd


def _check_ndvi_uniformity(ndvi_data: Optional[dict], year: int = 2025, threshold: float = 0.03) -> bool:
    """
    Check if NDVI data for a given year is suspiciously uniform across fields.
    
    Returns True if std dev < threshold (suggesting compositing artifact).
    """
    if not ndvi_data:
        return False
    
    year_values = []
    for field_id, ndvi_info in ndvi_data.items():
        if 'by_crop' in ndvi_info:
            by_crop = ndvi_info['by_crop']
            for crop in ['corn', 'soybean']:
                if crop in by_crop:
                    data = by_crop[crop]
                    mean_ndvi = data.get('mean_ndvi')
                    years = data.get('years', [])
                    if mean_ndvi and year in years:
                        year_values.append(mean_ndvi)
    
    if len(year_values) < 2:
        return False
    
    return np.std(year_values) < threshold


def _check_rainfall_canopy_correlation(ndvi_data: Optional[dict], weather_data: Optional[dict]) -> Optional[float]:
    """
    Calculate correlation between rainfall and NDVI across years.
    
    Returns correlation coefficient (-1 to +1):
    - Positive: more rain → higher canopy
    - Negative: more rain → lower canopy (wet stress/waterlogging)
    - None: insufficient data
    """
    if not ndvi_data or not weather_data:
        return None
    
    # Get year-level NDVI means
    ndvi_by_year = {}
    for field_id, ndvi_info in ndvi_data.items():
        if 'by_crop' in ndvi_info:
            by_crop = ndvi_info['by_crop']
            for crop in ['corn', 'soybean']:
                if crop in by_crop:
                    data = by_crop[crop]
                    mean_ndvi = data.get('mean_ndvi')
                    years = data.get('years', [])
                    if mean_ndvi and years:
                        for year in years:
                            if year not in ndvi_by_year:
                                ndvi_by_year[year] = []
                            ndvi_by_year[year].append(mean_ndvi)
    
    # Get year-level rainfall from first field
    rain_by_year = {}
    for field_id, field_weather in weather_data.items():
        if 'by_year' in field_weather:
            for year_data in field_weather['by_year']:
                year = year_data.get('year')
                precip = year_data.get('precip_mm')
                if year and precip is not None:
                    rain_by_year[year] = precip
            break  # Use only first field (weather is uniform)
    
    # Calculate correlation for shared years
    shared_years = [y for y in ndvi_by_year if y in rain_by_year]
    if len(shared_years) < 3:
        return None
    
    ndvi_means = [np.mean(ndvi_by_year[y]) for y in shared_years]
    rain_means = [rain_by_year[y] for y in shared_years]
    
    if np.std(ndvi_means) == 0 or np.std(rain_means) == 0:
        return None
    
    return float(np.corrcoef(rain_means, ndvi_means)[0, 1])


def _is_irrigated_region(farm_metadata: dict) -> bool:
    """
    Detect if grower is in an irrigated region based on county or state metadata.
    
    Returns True if likely irrigated (e.g., Buffalo County, NE or other center-pivot areas).
    """
    farm_slug = farm_metadata.get('farm_slug', '').lower()
    display_name = farm_metadata.get('display_name', '').lower()
    
    # Buffalo County, Nebraska is known for center-pivot irrigation
    irrigated_regions = ['buffalo', 'center-pivot', 'irrigated', 'pivot']
    
    for region in irrigated_regions:
        if region in farm_slug or region in display_name:
            return True
    
    return False


def build_narrative(
    ctx,
    soil_health: Optional[pd.DataFrame],
    risk: Optional[pd.DataFrame],
    constraints: Optional[pd.DataFrame] = None,
    ndvi_data: Optional[dict] = None,
    weather_data: Optional[dict] = None,
) -> dict:
    """
    Build interpretation narrative blocks.

    Args:
        ctx: GrowerContext
        soil_health: custom SSURGO suitability DataFrame (or None)
        risk: Field Risk Index DataFrame (or None)
        constraints: transparent SSURGO constraint-profile DataFrame (or None)
        ndvi_data: NDVI data by field and crop for checking data quality
        weather_data: Weather data by field for rainfall-canopy correlation

    Returns:
        dict with keys: 'summary', 'top_risk_fields',
        'soil_opportunities', 'constraint_opportunities', 'next_actions', 'caveats'
    """
    farm_metadata = getattr(ctx, "farm_metadata", {}) or {}
    grower_slug = getattr(ctx, "grower_slug", "grower")
    fields = getattr(ctx, "fields", []) or []

    display_name = (
        farm_metadata.get("display_name")
        or grower_slug.replace("-", " ").title()
    )
    region_label = (
        farm_metadata.get("region")
        or farm_metadata.get("state")
        or "the region"
    )

    caveats = [
        "Soil data is from the USDA SSURGO survey; it is not current soil testing.",
        "The SSURGO soil-constraint card uses documented thresholds, not a weighted composite.",
        "The custom SSURGO suitability index is a relative screen, not a validated soil-health score.",
        "NDVI is from satellite imagery; ground-truth with field scouting.",
        "Weather is farm-level and uniform across fields in this demo (context only).",
        "This dashboard supports planning; use agronomic advice for final decisions.",
    ]
    
    # Check for 2025 NDVI uniformity (possible compositing artifact)
    if _check_ndvi_uniformity(ndvi_data, year=2025, threshold=0.03):
        caveats.insert(
            3,
            "2025 NDVI data appears uniform across fields (possible satellite imagery or compositing issue). "
            "Verify with actual field observations and high-resolution imagery before action."
        )
    
    # Check for opposite rainfall-canopy correlation (not wet stress)
    rain_canopy_corr = _check_rainfall_canopy_correlation(ndvi_data, weather_data)
    if rain_canopy_corr is not None and rain_canopy_corr > 0.3:
        caveats.append(
            "Rainfall and canopy show positive correlation (wetter years → higher canopy). "
            "This farm may have good drainage or irrigation management; wet-year stress is not limiting."
        )

    summary = (
        f"This dashboard summarizes {len(fields)} field(s) at {display_name} "
        f"({region_label}) across the available seasons. The Field Risk Index shows "
        f"where NDVI stress, soil constraints, and rotation gaps concentrate. The "
        f"SSURGO soil-constraint profile flags limiting soil properties without "
        f"combining them into a weighted score."
    )
    
    # Add irrigation context if applicable
    if _is_irrigated_region(farm_metadata):
        summary += (
            " Center-pivot irrigation provides consistent water supply; "
            "rainfall variability is less limiting than in rainfed operations."
        )

    top_risk_fields = []
    if risk is not None and not risk.empty and "risk_score" in risk.columns:
        risk_sorted = risk.sort_values("risk_score", ascending=False).head(3)
        for _, row in risk_sorted.iterrows():
            rank = (
                int(row["risk_rank"])
                if "risk_rank" in row and pd.notna(row["risk_rank"])
                else ""
            )
            top_risk_fields.append({
                "field_id": row["field_id"],
                "risk_score": round(float(row["risk_score"]), 1),
                "reason": (
                    f"Rank {rank} of {len(risk)} by risk. "
                    "High NDVI variability and/or inherent field constraints."
                ),
            })
        top = top_risk_fields[0]
        summary += (
            f" Highest-priority field: {top['field_id']} "
            f"(risk {top['risk_score']}/100)."
        )

    constraint_opportunities = []
    if constraints is not None and not constraints.empty:
        prioritized = constraints.sort_values("sampling_priority").head(3)
        for _, row in prioritized.iterrows():
            constraint_opportunities.append(
                {
                    "field_id": row["field_id"],
                    "priority": int(row["sampling_priority"]),
                    "primary_factor": row["primary_factor"],
                    "primary_value": row["primary_value"],
                    "primary_status": row["primary_status"],
                    "constraint_count": int(row["constraint_count"]),
                }
            )
        if constraint_opportunities:
            top = constraint_opportunities[0]
            summary += (
                f" First field to investigate: {top['field_id']} "
                f"({top['primary_factor']} {top['primary_value']})."
            )

    soil_opportunities = []
    if (
        soil_health is not None
        and not soil_health.empty
        and "suitability_score" in soil_health.columns
    ):
        soil_sorted = soil_health.sort_values(
            "suitability_score", ascending=True
        ).head(2)
        for _, row in soil_sorted.iterrows():
            category = row.get("suitability_category", "unknown")
            soil_opportunities.append({
                "field_id": row["field_id"],
                "score": round(float(row["suitability_score"]), 1),
                "category": category,
                "recommendation": (
                    f"Suitability category: {category}. "
                    "Prioritize soil testing, drainage review, and amendment or rotation planning."
                ),
            })

    next_actions = [
        "Review the SSURGO soil-constraint card and confirm flagged factors with field scouting.",
        "Schedule soil testing for fields with multiple constraints before amending.",
        "Review rotation history for opportunities to diversify low-scoring fields.",
        "Track the next growing season's weather window for GDD accumulation and heat stress.",
    ]

    return {
        "summary": summary,
        "top_risk_fields": top_risk_fields,
        "soil_opportunities": soil_opportunities,
        "constraint_opportunities": constraint_opportunities,
        "next_actions": next_actions,
        "caveats": caveats,
    }
