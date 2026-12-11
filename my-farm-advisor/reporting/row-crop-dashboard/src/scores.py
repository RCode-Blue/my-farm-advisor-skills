"""
Scoring: two relative, within-grower scores with component breakdowns.

Suitability Index: threshold-based (agronomic bands per crop).
Risk Index: within-grower percentile ranks with zero-variance neutrality.
"""

import logging
from typing import Optional, Tuple, Literal

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# Agronomic thresholds for corn and soybean (primary crops in this region)
# Based on NRCS, university extension guidance, and crop physiology.
SUITABILITY_THRESHOLDS = {
    "corn": {
        "om_pct": {"poor": (0, 3.0), "acceptable": (3.0, 5.0), "good": (5.0, 100)},
        "cec": {"poor": (0, 15), "acceptable": (15, 25), "good": (25, 1000)},
        "aws_cm": {"poor": (0, 15), "acceptable": (15, 30), "good": (30, 1000)},
        "ph": {"poor": (0, 5.5), "acceptable": (5.5, 7.5), "good": (7.5, 100)},
        "erosion": {"good": "none", "acceptable": "slight", "poor": ["moderate", "severe"]},
        "drainage": {"good": ["well", "excellent"], "acceptable": ["moderately well", "somewhat poorly"], "poor": ["poorly", "very poorly"]},
    },
    "soybean": {
        "om_pct": {"poor": (0, 3.0), "acceptable": (3.0, 5.0), "good": (5.0, 100)},
        "cec": {"poor": (0, 15), "acceptable": (15, 25), "good": (25, 1000)},
        "aws_cm": {"poor": (0, 15), "acceptable": (15, 30), "good": (30, 1000)},
        "ph": {"poor": (0, 5.8), "acceptable": (5.8, 7.5), "good": (7.5, 100)},
        "erosion": {"good": "none", "acceptable": "slight", "poor": ["moderate", "severe"]},
        "drainage": {"good": ["well", "excellent"], "acceptable": ["moderately well", "somewhat poorly"], "poor": ["poorly", "very poorly"]},
    },
}


def _get_dominant_crop(field_id: str, rotation_data: Optional[dict]) -> str:
    """
    Determine dominant crop for a field (corn or soybean).
    
    Args:
        field_id: field identifier
        rotation_data: rotation dict from load_rotation()
    
    Returns:
        "corn", "soybean", or "other"
    """
    if not rotation_data or field_id not in rotation_data:
        return "other"
    
    rot = rotation_data[field_id]
    corn_years = rot.get("corn_years", 0)
    soybean_years = rot.get("soybean_years", 0)
    
    if corn_years > soybean_years:
        return "corn"
    elif soybean_years > corn_years:
        return "soybean"
    else:
        return "other"


def _classify_component(
    value: Optional[float],
    thresholds: dict,
    component_type: Literal["range", "category"],
) -> str:
    """
    Classify a single component (OM, CEC, etc.) into poor/acceptable/good.
    
    Args:
        value: numeric or string value
        thresholds: dict with keys "poor", "acceptable", "good"
                    - for range: tuple (min, max)
                    - for category: string or list of strings
        component_type: "range" for numeric, "category" for string
    
    Returns:
        "poor", "acceptable", "good", or "unknown"
    """
    if value is None:
        return "unknown"
    
    if component_type == "range":
        value = float(value)
        for category in ["good", "acceptable", "poor"]:
            if category in thresholds:
                lo, hi = thresholds[category]
                if lo <= value < hi:
                    return category
        return "unknown"
    
    elif component_type == "category":
        # value is string; thresholds[category] is string or list of strings
        value_lower = str(value).strip().lower()
        for category in ["good", "acceptable", "poor"]:
            if category in thresholds:
                allowed = thresholds[category]
                if isinstance(allowed, str):
                    if value_lower == allowed.lower() or allowed.lower() in value_lower:
                        return category
                elif isinstance(allowed, list):
                    if any(a.lower() == value_lower or a.lower() in value_lower for a in allowed):
                        return category
        return "unknown"
    
    return "unknown"


def _suitability_category_to_score(category: str) -> float:
    """Convert category name to numeric score for weighted combination."""
    return {"good": 1.0, "acceptable": 0.5, "poor": 0.0, "unknown": 0.5}[category]


def compute_suitability_index(
    fields: list,
    soil_data: Optional[dict],
    rotation_data: Optional[dict] = None,
) -> Optional[pd.DataFrame]:
    """
    SSURGO Suitability Index: threshold-based (agronomic bands per crop).
    
    Classifies each field's soil components (OM, CEC, AWC, pH, erosion, drainage)
    against crop-specific thresholds. Combines classifications into an overall
    suitability category and numeric score.
    
    Inputs per field: OM, CEC, AWC, pH, erosion risk, drainage class (all from SSURGO).
    Dominant crop: inferred from rotation history (corn or soybean preferred).
    
    Returns:
        DataFrame with field_id, suitability_category, suitability_score (0-100),
        and per-component classifications.
        None if soil data missing or insufficient fields.
    """
    if not soil_data or not fields:
        logger.warning("No soil data or fields provided")
        return None
    
    rows = []
    
    for field in fields:
        field_id = field["field_id"]
        if field_id not in soil_data:
            logger.debug(f"No soil data for {field_id}")
            continue
        
        soil = soil_data[field_id]
        
        # Determine crop for this field
        crop = _get_dominant_crop(field_id, rotation_data)
        if crop == "other" or crop not in SUITABILITY_THRESHOLDS:
            crop = "corn"  # Default to corn if unknown
        
        thresholds = SUITABILITY_THRESHOLDS[crop]
        
        # Extract raw components
        om_pct = soil.get("avg_om_pct")
        cec = soil.get("avg_cec")
        aws_cm = soil.get("total_aws_cm")
        ph = soil.get("avg_ph")
        erosion_raw = soil.get("erosion_risk", "").strip().lower()
        drainage_raw = soil.get("drainage_class", "").strip()
        
        # Classify each component
        om_cat = _classify_component(om_pct, thresholds["om_pct"], "range")
        cec_cat = _classify_component(cec, thresholds["cec"], "range")
        aws_cat = _classify_component(aws_cm, thresholds["aws_cm"], "range")
        ph_cat = _classify_component(ph, thresholds["ph"], "range")
        erosion_cat = _classify_component(erosion_raw, thresholds["erosion"], "category")
        drainage_cat = _classify_component(drainage_raw, thresholds["drainage"], "category")
        
        # Combine classifications into overall category
        # Heuristic: if any "poor", overall is poor; if any "unknown", overall is acceptable;
        # else if all "good", overall is good; else acceptable.
        categories = [om_cat, cec_cat, aws_cat, ph_cat, erosion_cat, drainage_cat]
        
        if "poor" in categories:
            overall_cat = "poor"
        elif "unknown" in categories and "good" not in categories:
            overall_cat = "acceptable"
        elif all(c == "good" for c in categories if c != "unknown"):
            overall_cat = "good"
        else:
            overall_cat = "acceptable"
        
        # Compute numeric score: weighted average of component scores
        component_scores = [_suitability_category_to_score(c) for c in categories]
        suitability_score = np.mean(component_scores) * 100  # 0-100 scale
        
        rows.append({
            "field_id": field_id,
            "dominant_crop": crop,
            "suitability_category": overall_cat,
            "suitability_score": suitability_score,
            "om_category": om_cat,
            "cec_category": cec_cat,
            "aws_category": aws_cat,
            "ph_category": ph_cat,
            "erosion_category": erosion_cat,
            "drainage_category": drainage_cat,
            "raw_om_pct": om_pct,
            "raw_cec": cec,
            "raw_aws_cm": aws_cm,
            "raw_ph": ph,
            "raw_erosion": erosion_raw,
            "raw_drainage": drainage_raw,
        })
    
    if not rows:
        logger.warning("No fields with soil data to score")
        return None
    
    df = pd.DataFrame(rows)
    return df[["field_id", "dominant_crop", "suitability_category", "suitability_score",
               "om_category", "cec_category", "aws_category", "ph_category", 
               "erosion_category", "drainage_category",
               "raw_om_pct", "raw_cec", "raw_aws_cm", "raw_ph", "raw_erosion", "raw_drainage"]]


def _percentile_rank(series: pd.Series) -> pd.Series:
    """
    Compute within-group percentile rank (0-1) with neutral handling of ties/zero-variance.

    Args:
        series: numeric values

    Returns:
        Series of percentile ranks (0-1); all same value → 0.5 for all
    """
    if series.std() == 0 or series.isna().all():
        # Zero variance: all fields are equally good/bad
        return pd.Series(0.5, index=series.index)
    
    # Percentile rank: (count of values ≤ this value - 1) / (N - 1)
    # This handles ties naturally by averaging ranks
    ranks = series.rank(method="average")
    return (ranks - 1) / (len(series) - 1)


def compute_soil_health(fields: list, soil_data: Optional[dict]) -> Optional[pd.DataFrame]:
    """
    SSURGO Suitability (custom) index (higher = better).

    This is a project-specific weighted composite, not a validated soil-health
    score. Prefer the transparent constraint profile in ``constraints.py`` for
    defensible reporting.

    Inputs: OM, CEC, AWC, drainage, pH suitability, erosion.
    Within-grower normalization only.

    Weights:
        - Organic matter (avg_om_pct): 0.30
        - Available water (total_aws_cm): 0.20
        - CEC (avg_cec): 0.15
        - Drainage class: 0.15
        - pH suitability (closer to 6.5 better): 0.10
        - Erosion risk: 0.10

    Returns:
        DataFrame with field_id, soil_health_score, soil_health_rank (1=best),
        coverage, and component percentiles/raw values.
        None if soil data missing or insufficient fields.

    Raises:
        No; logs warnings and returns None on data issues.
    """
    if not soil_data or not fields:
        logger.warning("No soil data or fields provided")
        return None
    
    # Drainage class ordinal: excellent→1.0, well→0.9, moderately well→0.8, 
    # somewhat poorly→0.55, poorly→0.3, very poorly→0.1
    drainage_map = {
        "Excellent": 1.0,
        "Well drained": 0.9,
        "Well": 0.9,
        "Moderately well drained": 0.8,
        "Moderately well": 0.8,
        "Somewhat poorly drained": 0.55,
        "Somewhat poorly": 0.55,
        "Poorly drained": 0.3,
        "Poorly": 0.3,
        "Very poorly drained": 0.1,
        "Very poorly": 0.1,
    }
    
    # Erosion risk ordinal: none→1.0, slight→0.8, moderate→0.6, severe→0.3
    erosion_map = {
        "none": 1.0,
        "slight": 0.8,
        "moderate": 0.6,
        "severe": 0.3,
    }
    
    rows = []
    for field in fields:
        field_id = field["field_id"]
        if field_id not in soil_data:
            logger.debug(f"No soil data for {field_id}")
            continue
        
        soil = soil_data[field_id]
        
        # Extract raw components
        om_pct = soil.get("avg_om_pct")
        aws_cm = soil.get("total_aws_cm")
        cec = soil.get("avg_cec")
        drainage_raw = soil.get("drainage_class", "").strip()
        ph = soil.get("avg_ph")
        erosion_raw = soil.get("erosion_risk", "").strip().lower()
        
        # Compute pH suitability: 1 - min(|pH - 6.5| / 1.5, 1)
        ph_suitability = None
        if ph is not None:
            ph_suitability = 1 - min(abs(ph - 6.5) / 1.5, 1.0)
        
        # Prefer the area-weighted drainage index when the loader supplied it;
        # otherwise fall back to the ordinal class mapping.
        drainage_index = soil.get("drainage_index")
        try:
            drainage_score = (
                min(1.0, max(0.0, float(drainage_index)))
                if drainage_index is not None
                else drainage_map.get(drainage_raw, 0.5)
            )
        except (TypeError, ValueError):
            drainage_score = drainage_map.get(drainage_raw, 0.5)
        erosion_score = erosion_map.get(erosion_raw, 0.5)
        
        rows.append({
            "field_id": field_id,
            "raw_om_pct": om_pct,
            "raw_aws_cm": aws_cm,
            "raw_cec": cec,
            "raw_drainage": drainage_raw,
            "raw_drainage_score": drainage_score,
            "raw_ph": ph,
            "raw_ph_suitability": ph_suitability,
            "raw_erosion": erosion_raw,
            "raw_erosion_score": erosion_score,
        })
    
    if not rows:
        logger.warning("No fields with soil data to score")
        return None
    
    df = pd.DataFrame(rows)
    
    # Normalize components to 0-1 percentile rank
    components = [
        ("om_pct", "raw_om_pct", 0.30),
        ("aws_cm", "raw_aws_cm", 0.20),
        ("cec", "raw_cec", 0.15),
        ("drainage_score", "raw_drainage_score", 0.15),
        ("ph_suitability", "raw_ph_suitability", 0.10),
        ("erosion_score", "raw_erosion_score", 0.10),
    ]
    
    for norm_name, raw_name, weight in components:
        # Percentile rank (0-1)
        pct_name = f"pct_{norm_name}"
        df[pct_name] = _percentile_rank(pd.to_numeric(df[raw_name], errors="coerce"))
        # Fill NaN with 0.5 (neutral) for missing values
        df[pct_name] = df[pct_name].fillna(0.5)
    
    # Compute weighted sum (all weights included, treating missing as 0.5)
    pct_cols = [f"pct_{c[0]}" for c in components]
    weights = [c[2] for c in components]
    
    # Normalize weights to 1
    total_weight = sum(weights)
    
    # Weighted average
    df["soil_health_score"] = sum(df[col] * w / total_weight for col, w in zip(pct_cols, weights)) * 100
    df["soil_health_score"] = df["soil_health_score"].clip(0, 100)
    
    # Coverage: fraction of non-neutral (non-0.5) components
    # If a component is exactly 0.5, we don't know if it's truly neutral or missing data
    # For now, assume all available = full coverage
    df["soil_health_coverage"] = 1.0
    
    # Rank (1 = best)
    df["soil_health_rank"] = df["soil_health_score"].rank(method="min", ascending=False).astype(int)
    
    return df[["field_id", "soil_health_score", "soil_health_rank", "soil_health_coverage",
               "pct_om_pct", "pct_aws_cm", "pct_cec", "pct_drainage_score", "pct_ph_suitability", "pct_erosion_score",
               "raw_om_pct", "raw_aws_cm", "raw_cec", "raw_drainage", "raw_ph", "raw_erosion"]]


def compute_risk_index(
    fields: list,
    weather_data: Optional[dict],
    ndvi_data: Optional[dict],
    soil_data: Optional[dict],
    rotation_data: Optional[dict] = None,
) -> Optional[pd.DataFrame]:
    """
    Field Risk Index (higher = needs attention).

    Inputs: crop-aware NDVI mean/peak gaps, drainage, erosion, rotation diversity.
    Weather is context-only (documented flag when uniform).

    Weights:
        - NDVI seasonal-mean gap vs crop peers: 0.35
        - NDVI peak-95 gap vs crop peers: 0.15
        - Drainage constraint (poorly drained): 0.20
        - Erosion risk: 0.15
        - Rotation diversity gap (1 - alternation_rate): 0.15

    Within-grower normalization only.
    Framing: next-season (2027) decision support.

    Returns:
        DataFrame with field_id, risk_score, risk_rank (1=highest risk), coverage,
        component percentiles/raw values, and NDVI confidence flags.
        None if critical data missing.

    Raises:
        No; logs warnings and returns None on data issues.

    Note: This score measures relative risk within a grower's portfolio.
    Continuous corn is a legitimate system; this metric measures rotation diversity,
    not a verdict on management quality.
    """
    if not fields:
        logger.warning("No fields provided")
        return None
    
    rows = []
    
    for field in fields:
        field_id = field["field_id"]
        
        # Collect available data
        ndvi_info = ndvi_data.get(field_id) if ndvi_data else None
        soil_info = soil_data.get(field_id) if soil_data else None
        rotation_info = rotation_data.get(field_id) if rotation_data else None
        
        # Extract NDVI gaps (vs crop-aware peer median)
        ndvi_mean_gap = None
        ndvi_peak_gap = None
        n_years_corn = None
        n_years_soy = None
        ndvi_confidence = "unknown"
        
        if ndvi_info and "by_crop" in ndvi_info:
            by_crop = ndvi_info["by_crop"]
            if "corn" in by_crop:
                n_years_corn = by_crop["corn"].get("n_years", 0)
            if "soybean" in by_crop:
                n_years_soy = by_crop["soybean"].get("n_years", 0)
            
            # Confidence is based on the dominant crop's season count. Requiring
            # both corn and soybean to have 3+ seasons is impossible in a normal
            # 5-season rotation and wrongly flagged every rotated field.
            season_counts = [
                count for count in (n_years_corn, n_years_soy) if count
            ]
            if season_counts:
                ndvi_confidence = "low" if max(season_counts) < 3 else "adequate"
        
        # Extract drainage and erosion
        drainage_raw = soil_info.get("drainage_class", "").strip() if soil_info else None
        erosion_raw = soil_info.get("erosion_risk", "").strip().lower() if soil_info else None
        
        drainage_score = None
        poor_share = soil_info.get("drainage_poor_share") if soil_info else None
        try:
            poor_share = float(poor_share) if poor_share is not None else None
        except (TypeError, ValueError):
            poor_share = None

        if poor_share is not None:
            # Continuous risk: the share of the field that is poorly drained.
            drainage_score = min(1.0, max(0.0, poor_share))
        elif drainage_raw:
            # Poorly drained → higher risk (1.0 for risk)
            # Well drained → lower risk (0.0 for risk)
            if "poorly" in drainage_raw.lower():
                drainage_score = 1.0
            elif "well" in drainage_raw.lower():
                drainage_score = 0.0
            elif "moderately" in drainage_raw.lower() or "somewhat" in drainage_raw.lower():
                drainage_score = 0.5
            else:
                drainage_score = 0.5
        
        erosion_score = None
        if erosion_raw:
            # Higher erosion risk → higher risk
            erosion_map = {"none": 0.0, "slight": 0.33, "moderate": 0.67, "severe": 1.0}
            erosion_score = erosion_map.get(erosion_raw, 0.5)
        
        # Extract rotation diversity
        rotation_diversity_gap = None
        if rotation_info:
            alternation_rate = rotation_info.get("alternation_rate", 0.0)
            # Gap = 1 - alternation_rate; higher gap = more uniform = more risk
            rotation_diversity_gap = 1.0 - alternation_rate
        
        rows.append({
            "field_id": field_id,
            "raw_ndvi_mean_gap": ndvi_mean_gap,
            "raw_ndvi_peak_gap": ndvi_peak_gap,
            "raw_drainage": drainage_score,
            "raw_erosion": erosion_score,
            "raw_rotation_diversity_gap": rotation_diversity_gap,
            "n_years_corn": n_years_corn,
            "n_years_soy": n_years_soy,
            "ndvi_confidence": ndvi_confidence,
        })
    
    if not rows:
        logger.warning("No fields with data for risk scoring")
        return None
    
    df = pd.DataFrame(rows)
    
    # Normalize NDVI gaps within-grower by crop.
    # gap = field_mean - crop_peer_median (positive = better canopy).
    # Risk is higher when the gap is negative, so the percent score is
    # 0.5 - gap/scale, clipped to [0, 1].

    ndvi_corn_means = []
    ndvi_soy_means = []
    ndvi_corn_peaks = []
    ndvi_soy_peaks = []

    # Collect crop-wise NDVI means and peaks across fields.
    for _, row in df.iterrows():
        field_id = row["field_id"]
        ndvi_info = ndvi_data.get(field_id) if ndvi_data else None
        if ndvi_info and "by_crop" in ndvi_info:
            by_crop = ndvi_info["by_crop"]
            if "corn" in by_crop and by_crop["corn"].get("mean_ndvi"):
                ndvi_corn_means.append(by_crop["corn"]["mean_ndvi"])
            if "soybean" in by_crop and by_crop["soybean"].get("mean_ndvi"):
                ndvi_soy_means.append(by_crop["soybean"]["mean_ndvi"])
            if "corn" in by_crop and by_crop["corn"].get("peak_95"):
                ndvi_corn_peaks.append(by_crop["corn"]["peak_95"])
            if "soybean" in by_crop and by_crop["soybean"].get("peak_95"):
                ndvi_soy_peaks.append(by_crop["soybean"]["peak_95"])

    corn_peer_median = np.median(ndvi_corn_means) if ndvi_corn_means else 0.5
    soy_peer_median = np.median(ndvi_soy_means) if ndvi_soy_means else 0.5
    corn_peer_peak = np.median(ndvi_corn_peaks) if ndvi_corn_peaks else 0.85
    soy_peer_peak = np.median(ndvi_soy_peaks) if ndvi_soy_peaks else 0.85

    # Compute gap for each field.
    ndvi_mean_gaps = []
    ndvi_peak_gaps = []
    raw_mean_gaps = []
    raw_peak_gaps = []

    for _, row in df.iterrows():
        field_id = row["field_id"]
        ndvi_info = ndvi_data.get(field_id) if ndvi_data else None

        raw_mean_gap = 0.0
        raw_peak_gap = 0.0

        if ndvi_info and "by_crop" in ndvi_info:
            by_crop = ndvi_info["by_crop"]

            # Use the field's dominant crop and compare it to crop peers.
            if "corn" in by_crop and by_crop["corn"].get("mean_ndvi"):
                raw_mean_gap = (
                    by_crop["corn"]["mean_ndvi"] - corn_peer_median
                )
                if by_crop["corn"].get("peak_95"):
                    raw_peak_gap = (
                        by_crop["corn"]["peak_95"] - corn_peer_peak
                    )
            elif "soybean" in by_crop and by_crop["soybean"].get("mean_ndvi"):
                raw_mean_gap = (
                    by_crop["soybean"]["mean_ndvi"] - soy_peer_median
                )
                if by_crop["soybean"].get("peak_95"):
                    raw_peak_gap = (
                        by_crop["soybean"]["peak_95"] - soy_peer_peak
                    )

        # Positive gap (better canopy) lowers risk.
        mean_gap = max(0.0, min(1.0, 0.5 - raw_mean_gap / 0.1))
        peak_gap = max(0.0, min(1.0, 0.5 - raw_peak_gap / 0.05))

        ndvi_mean_gaps.append(mean_gap)
        ndvi_peak_gaps.append(peak_gap)
        raw_mean_gaps.append(raw_mean_gap)
        raw_peak_gaps.append(raw_peak_gap)

    df["pct_ndvi_mean"] = ndvi_mean_gaps
    df["pct_ndvi_peak"] = ndvi_peak_gaps
    df["raw_ndvi_mean_gap"] = raw_mean_gaps
    df["raw_ndvi_peak_gap"] = raw_peak_gaps
    
    # Normalize other components to percentile rank
    components = [
        ("drainage", "raw_drainage", 0.20),
        ("erosion", "raw_erosion", 0.15),
        ("rotation_diversity_gap", "raw_rotation_diversity_gap", 0.15),
    ]
    
    for norm_name, raw_name, weight in components:
        pct_name = f"pct_{norm_name}"
        df[pct_name] = _percentile_rank(pd.to_numeric(df[raw_name], errors="coerce"))
        # Fill NaN with 0.5 (neutral)
        df[pct_name] = df[pct_name].fillna(0.5)
    
    # Compute weighted sum with all 5 components
    pct_cols = ["pct_ndvi_mean", "pct_ndvi_peak", "pct_drainage", "pct_erosion", "pct_rotation_diversity_gap"]
    weights = [0.35, 0.15, 0.20, 0.15, 0.15]
    total_weight = sum(weights)
    
    # Weighted average
    df["risk_score"] = sum(df[col] * w / total_weight for col, w in zip(pct_cols, weights)) * 100
    df["risk_score"] = df["risk_score"].clip(0, 100)
    
    # Coverage: all components available
    df["risk_coverage"] = 1.0
    
    # Rank (1 = highest risk)
    df["risk_rank"] = df["risk_score"].rank(method="min", ascending=False).astype(int)
    
    return df[["field_id", "risk_score", "risk_rank", "risk_coverage",
               "pct_ndvi_mean", "pct_ndvi_peak", "pct_drainage", "pct_erosion", "pct_rotation_diversity_gap",
               "raw_ndvi_mean_gap", "raw_ndvi_peak_gap", "raw_drainage", "raw_erosion", "raw_rotation_diversity_gap",
               "n_years_corn", "n_years_soy", "ndvi_confidence"]]
