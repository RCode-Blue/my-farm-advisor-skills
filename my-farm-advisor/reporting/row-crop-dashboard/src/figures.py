"""
Plotly figure builders: exploratory visuals, map, weather, soil.

All figures are interactive, offline, GeoJSON inline.
"""

import json
import logging
from typing import Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

logger = logging.getLogger(__name__)


def _ndvi_year_matrix(ctx, ndvi_data: dict) -> Optional[dict]:
    """
    Extract per-field-year NDVI means from raster composites.

    Uses lazy rasterio import; gracefully returns None if unavailable or on error.
    Returns {field_id: {year: {"mean_ndvi": float, "crop": str}}}.
    """
    if not ndvi_data:
        return None

    try:
        import rasterio
    except ImportError:
        logger.warning("rasterio not available; NDVI heatmap will show card summary only")
        return None

    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id
        feature_dir = field_path / "derived" / "features"

        if not feature_dir.exists():
            continue

        field_data = {}
        for year in range(2021, 2026):
            tif_path = feature_dir / f"ndvi_year_{year}_composite.tif"
            if tif_path.exists():
                try:
                    with rasterio.open(tif_path) as src:
                        arr = src.read(1, masked=True)
                        mean_val = float(np.nanmean(arr))
                        # Get crop from ndvi_data
                        crop = "Unknown"
                        if field_id in ndvi_data and "by_crop" in ndvi_data[field_id]:
                            by_crop = ndvi_data[field_id]["by_crop"]
                            # Find which crop matches this year
                            for crop_name, crop_info in by_crop.items():
                                if year in crop_info.get("years", []):
                                    crop = "Corn" if "corn" in crop_name.lower() else "Soybean"
                                    break
                        field_data[year] = {"mean_ndvi": mean_val, "crop": crop}
                except Exception as e:
                    logger.debug(f"Could not read {tif_path}: {e}")

        if field_data:
            result[field_id] = field_data

    return result if result else None


def fig_ndvi_variability(
    fields: list, ndvi_data: dict, ndvi_matrix: Optional[dict], region_config
) -> Optional[go.Figure]:
    """
    NDVI variability by field and season.

    Exploratory visual #1: how much does NDVI differ across fields and seasons?
    1×2 subplot: left = heatmap (field×year), right = crop-adjusted mean bar.

    Returns:
        Plotly Figure or None if data missing
    """
    if not ndvi_data or not fields:
        logger.warning("No NDVI data for fig_ndvi_variability")
        return None

    # Build data matrix: field × year
    # Prefer raster-extracted matrix if available
    matrix_to_use = ndvi_matrix if ndvi_matrix else {}

    years = list(range(2021, 2026))
    field_ids = [f["field_id"] for f in fields]

    # Build heatmap data
    heatmap_z = []
    heatmap_text = []
    for field_id in field_ids:
        row_z = []
        row_text = []
        for year in years:
            if matrix_to_use and field_id in matrix_to_use and year in matrix_to_use[field_id]:
                val = matrix_to_use[field_id][year]["mean_ndvi"]
                crop = matrix_to_use[field_id][year]["crop"]
            else:
                val = None
                crop = "?"
            row_z.append(val)
            row_text.append(crop)

        heatmap_z.append(row_z)
        heatmap_text.append(row_text)

    # Create figure with subplots
    fig = make_subplots(
        rows=1, cols=2,
        specs=[[{"type": "heatmap"}, {"type": "bar"}]],
        column_widths=[0.65, 0.35],
        horizontal_spacing=0.14,
    )

    # Left: heatmap
    fig.add_trace(
        go.Heatmap(
            z=heatmap_z,
            x=years,
            y=field_ids,
            text=heatmap_text,
            textfont=dict(size=10),
            colorscale="YlGn",
            showscale=True,
            colorbar=dict(
                x=0.575,
                xanchor="left",
                len=0.85,
                thickness=12,
                title=dict(text="Mean NDVI", side="top"),
                tickfont=dict(size=9),
            ),
            hovertemplate="%{y} %{x}: %{z:.3f} (%{text})<extra></extra>",
            name="",
        ),
        row=1, col=1
    )

    # Right: horizontal bar of crop-adjusted means
    crop_means = []
    for field_id in field_ids:
        if field_id in ndvi_data and "by_crop" in ndvi_data[field_id]:
            by_crop = ndvi_data[field_id]["by_crop"]
            # Average across crops, filtering out None values
            means = [v.get("mean_ndvi") for v in by_crop.values() if isinstance(v, dict) and "mean_ndvi" in v and v.get("mean_ndvi") is not None]
            if means:
                crop_means.append(np.nanmean(means) if any(x is None for x in means) else np.mean(means))
            else:
                crop_means.append(None)
        else:
            crop_means.append(None)

    fig.add_trace(
        go.Bar(
            x=crop_means,
            y=field_ids,
            orientation="h",
            marker=dict(color="lightblue"),
            hovertemplate="%{y}: %{x:.3f}<extra></extra>",
            name="Crop-avg NDVI"
        ),
        row=1, col=2
    )

    # Layout
    fig.update_xaxes(title_text="Year", row=1, col=1)
    fig.update_yaxes(title_text="Field", row=1, col=1)
    fig.update_xaxes(title_text="Mean NDVI", row=1, col=2)

    fig.update_layout(
        title="NDVI Variability by Field and Season (2021–2025)",
        height=400 + len(field_ids) * 15,
        showlegend=False,
    )

    return fig


def fig_climate_context(
    fields: list, weather_data: dict, region_config
) -> Optional[go.Figure]:
    """
    Growing-season precipitation + GDD vs year.

    Exploratory visual #2: farm-level climate context (not field-level).
    Precip bars + GDD line + heat-day markers.

    Returns:
        Plotly Figure or None if data missing
    """
    if not weather_data or not fields:
        logger.warning("No weather data for fig_climate_context")
        return None

    # Aggregate by year across fields
    sample_field = fields[0]["field_id"]
    if sample_field not in weather_data or "by_year" not in weather_data[sample_field]:
        logger.warning("No by_year weather data available")
        return None

    by_year = weather_data[sample_field]["by_year"]
    if not by_year:
        return None

    by_year_sorted = sorted(by_year, key=lambda x: x["year"])

    years = [x["year"] for x in by_year_sorted]
    precips = [x["precip_mm"] for x in by_year_sorted]
    gdds = [x["gdd"] for x in by_year_sorted]
    heat_days = [x["heat_days"] for x in by_year_sorted]
    gdd_unit = weather_data[sample_field].get("gdd_unit", "°F")

    fig = go.Figure()

    # Bars: precipitation
    fig.add_trace(
        go.Bar(
            x=years,
            y=precips,
            name="Precipitation",
            marker=dict(color="steelblue"),
            yaxis="y1",
            hovertemplate="Year %{x}: %{y:.1f} mm<extra></extra>"
        )
    )

    # Line: GDD (secondary axis)
    fig.add_trace(
        go.Scatter(
            x=years,
            y=gdds,
            name=f"Growing Degree Days ({gdd_unit})",
            line=dict(color="orange", width=3),
            yaxis="y2",
            mode="lines+markers",
            hovertemplate="Year %{x}: %{y:.0f} " + gdd_unit + "<extra></extra>"
        )
    )

    # Markers: heat days
    fig.add_trace(
        go.Scatter(
            x=years,
            y=heat_days,
            name="Heat Days (T>32°C)",
            mode="markers",
            marker=dict(size=8, color="red"),
            yaxis="y2",
            hovertemplate="Year %{x}: %{y:.0f} days<extra></extra>"
        )
    )

    # Layout with dual y-axes
    fig.update_layout(
        title="Farm-Level Climate Context (2021–2025)",
        xaxis=dict(title="Year"),
        yaxis=dict(title="Precipitation (mm)", side="left"),
        yaxis2=dict(title=f"GDD ({gdd_unit}) / Heat Days", overlaying="y", side="right"),
        hovermode="x unified",
        height=450,
    )

    return fig


def fig_field_map(
    fields: list, boundaries: dict, soil_scores: pd.DataFrame, risk_scores: pd.DataFrame, region_config
) -> Optional[go.Figure]:
    """
    Geospatial choropleth of fields colored by Risk Index or Soil Health Score.

    Returns:
        Plotly Figure (GeoJSON inline, no tile token) with Risk⇄Soil dropdown.
        None if geojson/scores missing.
    """
    if not boundaries or soil_scores is None or risk_scores is None:
        logger.warning("Missing boundaries or scores for fig_field_map")
        return None

    # Merge scores
    scores_merged = soil_scores[["field_id", "soil_health_score", "soil_health_rank"]].copy()
    scores_merged = scores_merged.merge(
        risk_scores[["field_id", "risk_score", "risk_rank"]],
        on="field_id"
    )

    # Build GeoJSON FeatureCollection
    features = []
    for field_id, geojson in boundaries.items():
        if geojson is None or "features" not in geojson:
            continue

        # Get scores for this field
        field_scores = scores_merged[scores_merged["field_id"] == field_id]
        if field_scores.empty:
            continue

        soil_score = field_scores["soil_health_score"].values[0]
        soil_rank = field_scores["soil_health_rank"].values[0]
        risk_score = field_scores["risk_score"].values[0]
        risk_rank = field_scores["risk_rank"].values[0]

        # Merge all features from the boundary GeoJSON
        for feature in geojson.get("features", []):
            props = feature.get("properties", {})
            props.update({
                "field_id": field_id,
                "soil_health_score": float(soil_score),
                "soil_health_rank": int(soil_rank),
                "risk_score": float(risk_score),
                "risk_rank": int(risk_rank),
            })
            feature["properties"] = props
            features.append(feature)

    if not features:
        logger.warning("No features to map")
        return None

    merged_geojson = {"type": "FeatureCollection", "features": features}

    field_ids = [f["properties"]["field_id"] for f in features]
    risk_vals = [f["properties"]["risk_score"] for f in features]
    risk_ranks = [f["properties"]["risk_rank"] for f in features]
    soil_vals = [f["properties"]["soil_health_score"] for f in features]
    soil_ranks = [f["properties"]["soil_health_rank"] for f in features]

    # Create figure with Risk Index initially.
    # Uses go.Choropleth (native geo) so no map tiles / network are required.
    fig = go.Figure()

    fig.add_trace(
        go.Choropleth(
            geojson=merged_geojson,
            featureidkey="properties.field_id",
            locations=field_ids,
            z=risk_vals,
            customdata=[[r] for r in risk_ranks],
            colorscale="Reds",
            zmin=0, zmax=100,
            marker_line_width=2,
            colorbar=dict(title="Risk Score", tickvals=[0, 25, 50, 75, 100]),
            hovertemplate="<b>%{location}</b><br>Risk: %{z:.1f} (rank %{customdata[0]}) <extra></extra>",
            name="Risk Index",
            visible=True,
        )
    )

    fig.add_trace(
        go.Choropleth(
            geojson=merged_geojson,
            featureidkey="properties.field_id",
            locations=field_ids,
            z=soil_vals,
            customdata=[[r] for r in soil_ranks],
            colorscale="Greens",
            zmin=0, zmax=100,
            marker_line_width=2,
            colorbar=dict(title="Soil Score", tickvals=[0, 25, 50, 75, 100]),
            hovertemplate="<b>%{location}</b><br>Soil: %{z:.1f} (rank %{customdata[0]}) <extra></extra>",
            name="Soil Health",
            visible=False,
        )
    )

    # Buttons for toggle
    fig.update_layout(
        updatemenus=[
            dict(
                type="dropdown",
                direction="down",
                x=0.01, y=0.99,
                buttons=[
                    dict(label="Field Risk Index", method="update", args=[{"visible": [True, False]}, {"title": "Field Risk Index (higher = needs attention)"}]),
                    dict(label="Soil Health Score", method="update", args=[{"visible": [False, True]}, {"title": "Soil Health Score (higher = better)"}]),
                ]
            )
        ]
    )

    fig.update_layout(
        title="Field Risk Index (higher = needs attention)",
        geo=dict(
            fitbounds="locations",
            showland=True,
            landcolor="#f2f2f2",
            showcountries=False,
            showcoastlines=False,
            showframe=False,
            bgcolor="white",
        ),
        height=600,
        margin=dict(l=0, r=0, t=40, b=0),
    )

    return fig


def fig_soil_comparison(
    fields: list, soil_scores: pd.DataFrame
) -> Optional[go.Figure]:
    """
    Field Soil Comparison: stacked contribution bars.

    Horizontal stacked bars show each field's soil-health points from organic
    matter, AWC, CEC, drainage, pH, and erosion. Texture now lives in its own
    dedicated triangle card (see :func:`fig_texture_triangle`).

    Returns:
        Plotly Figure or None if soil data missing
    """
    if soil_scores is None or soil_scores.empty:
        logger.warning("No soil scores for fig_soil_comparison")
        return None

    soil_sorted = soil_scores.sort_values("soil_health_score", ascending=True).copy()

    components = [
        ("OM", "pct_om_pct", 0.30),
        ("AWC", "pct_aws_cm", 0.20),
        ("CEC", "pct_cec", 0.15),
        ("Drain", "pct_drainage_score", 0.15),
        ("pH", "pct_ph_suitability", 0.10),
        ("Ero", "pct_erosion_score", 0.10),
    ]
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]

    for name, col, weight in components:
        soil_sorted[f"{name}_pts"] = soil_sorted[col] * weight * 100

    fig = go.Figure()
    for idx, (name, col, weight) in enumerate(components):
        fig.add_trace(
            go.Bar(
                y=soil_sorted["field_id"],
                x=soil_sorted[f"{name}_pts"],
                name=name,
                marker=dict(color=colors[idx]),
                orientation="h",
                hovertemplate="%{y}<br>" + name + ": %{x:.1f} pts<extra></extra>",
            )
        )

    fig.update_layout(
        title="Soil Health Component Contributions",
        barmode="stack",
        height=460,
        xaxis_title="Contribution to Score (points)",
        yaxis_title="Field",
        legend=dict(x=0.5, y=-0.18, orientation="h"),
        margin=dict(t=70, b=90),
    )
    return fig


TEXTURE_FIELD_PALETTE = [
    "#e6194B", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
    "#42d4f4", "#f032e6", "#9A6324", "#469990", "#808000",
    "#000075", "#800000",
]

TEXTURE_DEPTH_WINDOWS = (
    {"key": "topsoil", "label": "Topsoil (0–6 in)", "max_in": 6.0},
    {"key": "root", "label": "Root zone (0–24 in)", "max_in": 24.0},
    {"key": "control", "label": "Control section (0–40 in)", "max_in": 40.0},
)


def _texture_aggregate(
    sub: Optional[pd.DataFrame], depth_max: Optional[float]
) -> Optional[dict]:
    """
    Thickness-weighted texture composition for a horizon slice.

    Each horizon is weighted by component share (comppct_r) times the
    horizon thickness that falls inside the requested depth window.
    """
    if sub is None or sub.empty:
        return None
    df = sub.dropna(subset=["clay", "silt", "sand"])
    if df.empty:
        return None

    top = df["top_in"].clip(lower=0)
    if depth_max is None:
        bottom = df["bottom_in"]
    else:
        bottom = df["bottom_in"].clip(upper=depth_max)
    thickness = (bottom - top).clip(lower=0)
    keep = thickness > 0
    if not keep.any():
        return None
    df = df.loc[keep].copy()
    thickness = thickness.loc[keep]

    if "component_pct" in df.columns:
        comp = pd.to_numeric(df["component_pct"], errors="coerce")
    else:
        comp = pd.Series(100.0, index=df.index)
    if comp.notna().any():
        comp = comp.fillna(float(comp.median()))
    else:
        comp = pd.Series(100.0, index=df.index)

    weights = comp.clip(lower=0) * thickness
    wsum = float(weights.sum())
    if wsum <= 0:
        weights = thickness.astype(float)
        wsum = float(weights.sum())
    if wsum <= 0:
        return None

    clay = float((df["clay"] * weights).sum() / wsum)
    sand = float((df["sand"] * weights).sum() / wsum)
    silt = float((df["silt"] * weights).sum() / wsum)
    total = clay + sand + silt
    if total <= 0:
        return None
    clay, sand, silt = clay / total * 100, sand / total * 100, silt / total * 100

    components = int(df["component"].nunique()) if "component" in df.columns else 0
    return {
        "clay": clay,
        "sand": sand,
        "silt": silt,
        "components": components,
        "horizons": int(len(df)),
    }


def _restriction_depths(soil_restrictions: Optional[pd.DataFrame]) -> dict:
    """
    Shallowest restrictive feature per field.

    Returns ``{field_id: (top_in, kind)}``. Used to cap texture windows at the
    effective rooting depth instead of a nominal 24/40 in.
    """
    if soil_restrictions is None or soil_restrictions.empty:
        return {}
    if not {"field_id", "top_in"}.issubset(soil_restrictions.columns):
        return {}

    df = soil_restrictions.dropna(subset=["field_id", "top_in"]).copy()
    df["top_in"] = pd.to_numeric(df["top_in"], errors="coerce")
    df = df.dropna(subset=["top_in"])
    df = df[df["top_in"] > 0]
    if df.empty:
        return {}

    caps = {}
    for field_id, sub in df.groupby("field_id"):
        row = sub.loc[sub["top_in"].idxmin()]
        kind = row.get("kind")
        caps[str(field_id)] = (
            float(row["top_in"]),
            str(kind) if pd.notna(kind) else "",
        )
    return caps


def _effective_depth(
    window_max: Optional[float], cap: Optional[tuple]
) -> tuple:
    """Return (effective depth, cap depth, cap kind) for a window."""
    if not cap:
        return window_max, None, None
    cap_in, kind = cap
    if window_max is None or cap_in < window_max:
        return cap_in, cap_in, kind
    return window_max, None, None


def _clip_depth(df: pd.DataFrame, depth_max: Optional[float]) -> pd.DataFrame:
    """Clip a horizon frame to a depth without mutating the source."""
    out = df.copy()
    if depth_max is not None:
        out["bottom_in"] = pd.to_numeric(
            out["bottom_in"], errors="coerce"
        ).clip(upper=depth_max)
    return out


def _depth_band(top_in: float) -> str:
    if top_in < 6:
        return "0-6"
    if top_in < 24:
        return "6-24"
    return "24+"


def _texture_points(df: pd.DataFrame, classify) -> list:
    """
    Distinct texture points for the horizon overlay.

    Coincident horizons (same clay/silt/sand) are merged so the marker size
    represents the total thickness of that texture in the window; members are
    summarised for the hover callout.
    """
    if df is None or df.empty:
        return []

    d = df.dropna(subset=["clay", "sand", "silt"]).copy()
    if d.empty:
        return []

    d["top_in"] = pd.to_numeric(d["top_in"], errors="coerce").fillna(0.0)
    d["bottom_in"] = pd.to_numeric(d["bottom_in"], errors="coerce")
    d["thickness_in"] = (d["bottom_in"] - d["top_in"]).clip(lower=0)
    d = d[d["thickness_in"] > 0]
    if d.empty:
        return []

    d["_tkey"] = list(
        zip(d["clay"].round(1), d["silt"].round(1), d["sand"].round(1))
    )

    points = []
    for _, group in d.groupby("_tkey", sort=False):
        thickness = float(group["thickness_in"].sum())
        if thickness <= 0:
            continue
        clay = float(group["clay"].iloc[0])
        silt = float(group["silt"].iloc[0])
        sand = float(group["sand"].iloc[0])
        midpoint = (group["top_in"] + group["bottom_in"]) / 2.0
        weighted_mid = float(
            (midpoint * group["thickness_in"]).sum() / thickness
        )

        series = []
        for name in group.get("component", pd.Series(dtype=str)):
            name = str(name)
            if name and name not in series:
                series.append(name)

        points.append(
            {
                "clay": round(clay, 1),
                "silt": round(silt, 1),
                "sand": round(sand, 1),
                "thickness": round(thickness, 1),
                "mean_depth": round(weighted_mid, 1),
                "band": _depth_band(weighted_mid),
                "texture_class": classify(clay, silt, sand),
                "series": ", ".join(series) if series else "Unknown",
                "depth_text": (
                    f"{float(group['top_in'].min()):.0f}"
                    f"–{float(group['bottom_in'].max()):.0f} in span"
                ),
                "layers": int(len(group)),
            }
        )

    points.sort(key=lambda point: (point["mean_depth"], -point["thickness"]))
    return points


def _texture_horizon_source(
    texture_points: pd.DataFrame, soil_horizons: Optional[pd.DataFrame]
) -> pd.DataFrame:
    """Use SSURGO horizons when available, else treat texture rows as topsoil."""
    if soil_horizons is not None and not soil_horizons.empty:
        if {"top_in", "bottom_in"}.issubset(soil_horizons.columns):
            return soil_horizons
    proxy = texture_points.copy()
    proxy["top_in"] = 0.0
    proxy["bottom_in"] = 1.0
    if "component" not in proxy.columns and "compname" in proxy.columns:
        proxy["component"] = proxy["compname"]
    if "component_pct" not in proxy.columns and "comppct_r" in proxy.columns:
        proxy["component_pct"] = proxy["comppct_r"]
    return proxy


def _texture_detail(
    texture_points: pd.DataFrame,
    soil_horizons: Optional[pd.DataFrame],
    field_order: list,
    soil_restrictions: Optional[pd.DataFrame] = None,
) -> dict:
    """
    Build per-field, per-depth-window aggregates for the JS controls.

    Windows follow agronomic practice (topsoil, root zone, control section)
    and are capped at each field's shallowest restrictive feature.
    """
    from texture import classify

    source = _texture_horizon_source(texture_points, soil_horizons)
    caps = _restriction_depths(soil_restrictions)
    detail = {
        "windows": [dict(window) for window in TEXTURE_DEPTH_WINDOWS],
        "default_window": "root",
        "order": list(field_order),
        "fields": {},
        "all": {},
        "colors": {},
    }

    pooled = {window["key"]: [] for window in TEXTURE_DEPTH_WINDOWS}

    for i, field_id in enumerate(field_order):
        detail["colors"][field_id] = TEXTURE_FIELD_PALETTE[
            i % len(TEXTURE_FIELD_PALETTE)
        ]
        sub = source[source["field_id"] == field_id]
        cap = caps.get(str(field_id))
        per_window = {}

        for window in TEXTURE_DEPTH_WINDOWS:
            effective, cap_in, cap_kind = _effective_depth(window["max_in"], cap)
            clipped = _clip_depth(sub, effective)
            aggregate = _texture_aggregate(clipped, None)
            if aggregate is not None:
                aggregate["texture_class"] = classify(
                    aggregate["clay"], aggregate["silt"], aggregate["sand"]
                )
                aggregate["depth_in"] = effective
                aggregate["cap_in"] = cap_in
                aggregate["cap_kind"] = cap_kind
                aggregate["points"] = _texture_points(clipped, classify)
                pooled[window["key"]].append(clipped)
            per_window[window["key"]] = aggregate

        detail["fields"][field_id] = per_window

    for window in TEXTURE_DEPTH_WINDOWS:
        frames = [
            frame
            for frame in pooled[window["key"]]
            if frame is not None and not frame.empty
        ]
        if not frames:
            detail["all"][window["key"]] = None
            continue
        combined = pd.concat(frames, ignore_index=True)
        aggregate = _texture_aggregate(combined, None)
        if aggregate is not None:
            aggregate["texture_class"] = classify(
                aggregate["clay"], aggregate["silt"], aggregate["sand"]
            )
            aggregate["depth_in"] = window["max_in"]
            aggregate["cap_in"] = None
            aggregate["cap_kind"] = None
            aggregate["capped_fields"] = sum(
                1
                for field_id in field_order
                if (detail["fields"][field_id].get(window["key"]) or {}).get("cap_in")
            )
            aggregate["points"] = _texture_points(combined, classify)
        detail["all"][window["key"]] = aggregate

    return detail


def fig_texture_triangle(
    soil_scores: Optional[pd.DataFrame],
    texture_points: Optional[pd.DataFrame],
    soil_horizons: Optional[pd.DataFrame] = None,
    soil_restrictions: Optional[pd.DataFrame] = None,
) -> Optional[go.Figure]:
    """
    USDA soil texture triangle with 12 pastel class polygons.

    Shows one thickness-weighted aggregate marker per selection, with an
    optional horizon overlay. Windows follow agronomic practice (topsoil,
    root zone, control section) and are capped at restrictive-layer depth.
    Field and depth controls live in the report HTML; the bundled JavaScript
    restyles the markers from layout.meta.textureDetail.

    Returns:
        Plotly Figure or None if texture data missing
    """
    from texture import (
        LABEL_ANCHORS,
        USDA_POLYGONS,
        iter_polygon_xy,
        ternary_to_xy,
    )

    if texture_points is None or texture_points.empty:
        logger.warning("No texture points for fig_texture_triangle")
        return None

    fig = go.Figure()
    polygon_lookup = {name: verts for name, verts in iter_polygon_xy()}

    # --- Pastel class polygons -------------------------------------------------
    for key, spec in USDA_POLYGONS.items():
        verts = polygon_lookup[spec["name"]]
        xs = [p[0] for p in verts] + [verts[0][0]]
        ys = [p[1] for p in verts] + [verts[0][1]]
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=ys,
                mode="lines",
                fill="toself",
                fillcolor=spec["color"],
                line=dict(color="#9a9a9a", width=0.8),
                hoverinfo="skip",
                showlegend=False,
            )
        )

    # --- Triangle outline ------------------------------------------------------
    outline = [ternary_to_xy(0, 0), ternary_to_xy(100, 0),
               ternary_to_xy(0, 100), ternary_to_xy(0, 0)]
    fig.add_trace(
        go.Scatter(
            x=[p[0] for p in outline],
            y=[p[1] for p in outline],
            mode="lines",
            line=dict(color="#333333", width=1.4),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # --- Gridlines every 20% ---------------------------------------------------
    for value in (20, 40, 60, 80):
        segments = [
            # constant clay
            (ternary_to_xy(value, 0), ternary_to_xy(value, 100 - value)),
            # constant silt
            (ternary_to_xy(0, value), ternary_to_xy(100 - value, value)),
            # constant sand (clay + silt = 100 - value)
            (ternary_to_xy(0, 100 - value), ternary_to_xy(100 - value, 0)),
        ]
        for start, end in segments:
            fig.add_trace(
                go.Scatter(
                    x=[start[0], end[0]],
                    y=[start[1], end[1]],
                    mode="lines",
                    line=dict(color="rgba(0,0,0,0.14)", width=0.6),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )

    # --- Class labels ----------------------------------------------------------
    label_x, label_y, label_text = [], [], []
    for key, spec in USDA_POLYGONS.items():
        clay, silt = LABEL_ANCHORS[key]
        x, y = ternary_to_xy(clay, silt)
        label_x.append(x)
        label_y.append(y)
        label_text.append(spec["name"])
    fig.add_trace(
        go.Scatter(
            x=label_x,
            y=label_y,
            mode="text",
            text=label_text,
            textfont=dict(size=9, color="#444444"),
            hoverinfo="skip",
            showlegend=False,
        )
    )

    # --- Axis labels -----------------------------------------------------------
    fig.add_trace(
        go.Scatter(
            x=[0.5, 0.10, 0.90],
            y=[0.905, -0.085, -0.085],
            mode="text",
            text=["Clay %", "Sand %", "Silt %"],
            textfont=dict(size=11, color="#2c5aa0"),
            hoverinfo="skip",
            showlegend=False,
            cliponaxis=False,
        )
    )

    # --- Single aggregate marker, driven by the HTML depth/field selects -------
    if soil_scores is not None and not soil_scores.empty:
        field_order = [str(field_id) for field_id in soil_scores["field_id"]]
    else:
        field_order = sorted(
            texture_points["field_id"].dropna().astype(str).unique().tolist()
        )

    detail = _texture_detail(
        texture_points, soil_horizons, field_order, soil_restrictions
    )
    default_window = next(
        (w for w in detail["windows"] if w["key"] == detail["default_window"]),
        detail["windows"][0],
    )
    initial = detail["all"].get(default_window["key"])

    if initial:
        x, y = ternary_to_xy(initial["clay"], initial["silt"])
        marker_x, marker_y = [x], [y]
        marker_text = ["All fields"]
    else:
        marker_x, marker_y, marker_text = [], [], []

    fig.add_trace(
        go.Scatter(
            x=marker_x,
            y=marker_y,
            mode="markers+text",
            marker=dict(
                size=16,
                color="#1e3a5f",
                line=dict(color="#ffffff", width=1.8),
            ),
            text=marker_text,
            textposition="top center",
            textfont=dict(size=10, color="#1e3a5f"),
            name="Texture sample",
            showlegend=False,
            hoverinfo="none",
        )
    )

    fig.add_trace(
        go.Scatter(
            x=[],
            y=[],
            mode="markers",
            marker=dict(
                size=[],
                color=[],
                line=dict(color="#ffffff", width=1.2),
                opacity=0.9,
            ),
            name="Horizon samples",
            showlegend=False,
            visible=False,
            hoverinfo="none",
        )
    )

    fig.update_layout(
        title="USDA Soil Texture Triangle",
        height=560,
        margin=dict(t=90, l=10, r=10, b=30),
        xaxis=dict(
            visible=False, range=[-0.1, 1.1], fixedrange=False
        ),
        yaxis=dict(
            visible=False,
            range=[-0.14, 0.94],
            scaleanchor="x",
            scaleratio=1,
            fixedrange=False,
        ),
        dragmode="zoom",
        hovermode="closest",
        clickmode="event",
        uirevision="texture",
        plot_bgcolor="white",
        meta={"textureDetail": detail},
    )
    return fig
