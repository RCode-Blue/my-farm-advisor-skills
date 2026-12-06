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
        column_widths=[0.65, 0.35]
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
            colorbar=dict(x=0.45, len=0.5, title="Mean<br>NDVI"),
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

    # Add caveat
    caveat = "Corn/Soybean season counts vary by field; <3 seasons flagged as low-confidence."
    fig.add_annotation(
        text=caveat,
        xref="paper", yref="paper",
        x=0.5, y=-0.12,
        showarrow=False,
        font=dict(size=10, color="gray")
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

    # Add caveat
    caveat = "Farm-level climate is uniform across all fields; not a field-level risk driver."
    fig.add_annotation(
        text=caveat,
        xref="paper", yref="paper",
        x=0.5, y=-0.15,
        showarrow=False,
        font=dict(size=10, color="gray")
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

    # Create figure with Risk Index initially
    fig = go.Figure()

    # Add Risk Index choropleth
    fig.add_trace(
        go.Choroplethmap(
            geojson=merged_geojson,
            locations=[f["properties"]["field_id"] for f in features],
            z=[f["properties"]["risk_score"] for f in features],
            colorscale="Reds",
            zmin=0, zmax=100,
            marker_line_width=2,
            colorbar=dict(title="Risk Score", tickvals=[0, 25, 50, 75, 100]),
            hovertemplate="<b>%{properties[field_id]}</b><br>Risk: %{z:.1f} (rank %{properties[risk_rank]}) <extra></extra>",
            name="Risk Index",
            visible=True,
        )
    )

    # Add Soil Health Score choropleth (initially hidden)
    fig.add_trace(
        go.Choroplethmap(
            geojson=merged_geojson,
            locations=[f["properties"]["field_id"] for f in features],
            z=[f["properties"]["soil_health_score"] for f in features],
            colorscale="Greens",
            zmin=0, zmax=100,
            marker_line_width=2,
            colorbar=dict(title="Soil Score", tickvals=[0, 25, 50, 75, 100]),
            hovertemplate="<b>%{properties[field_id]}</b><br>Soil: %{z:.1f} (rank %{properties[soil_health_rank]}) <extra></extra>",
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
        map=dict(style="open-street-map", center=dict(lat=0, lon=0), zoom=10),
        height=600,
    )

    # Fit bounds
    if features:
        fig.update_geos(fitbounds="geojson")

    return fig


def fig_soil_comparison(
    fields: list, soil_scores: pd.DataFrame, texture_points: Optional[pd.DataFrame], region_config
) -> Optional[go.Figure]:
    """
    Field Soil Comparison: stacked contribution bars + texture triangle.

    Left: horizontal stacked bars (OM/AWC/CEC/drainage/pH/erosion), sorted by score.
    Right: ternary triangle showing field texture positions (clay/sand/silt).

    Returns:
        Plotly Figure or None if soil data missing
    """
    if soil_scores is None or soil_scores.empty:
        logger.warning("No soil scores for fig_soil_comparison")
        return None

    # Sort by soil health score
    soil_sorted = soil_scores.sort_values("soil_health_score", ascending=True).copy()

    # Create subplots: xy (left) + ternary (right)
    fig = make_subplots(
        rows=1, cols=2,
        specs=[[{"type": "xy"}, {"type": "ternary"}]],
        column_widths=[1.5, 1],
        horizontal_spacing=0.15
    )

    # Left: stacked contribution bars
    # Compute contribution points per component
    components = [
        ("OM", "pct_om_pct", 0.30),
        ("AWC", "pct_aws_cm", 0.20),
        ("CEC", "pct_cec", 0.15),
        ("Drain", "pct_drainage_score", 0.15),
        ("pH", "pct_ph_suitability", 0.10),
        ("Ero", "pct_erosion_score", 0.10),
    ]

    # Build bar chart
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b"]

    for idx, (name, col, weight) in enumerate(components):
        soil_sorted[f"{name}_pts"] = soil_sorted[col] * weight * 100

    for idx, (name, col, weight) in enumerate(components):
        fig.add_trace(
            go.Bar(
                y=soil_sorted["field_id"],
                x=soil_sorted[f"{name}_pts"],
                name=name,
                marker=dict(color=colors[idx]),
                orientation="h",
                hovertemplate="%{y}<br>" + name + ": %{x:.1f} pts<extra></extra>",
            ),
            row=1, col=1
        )

    # Update left plot layout
    fig.update_xaxes(title_text="Contribution to Score (points)", row=1, col=1)
    fig.update_yaxes(title_text="Field", row=1, col=1)

    # Right: texture triangle (ternary)
    if texture_points is not None and not texture_points.empty:
        # Per-horizon points (all points)
        fig.add_trace(
            go.Scatterternary(
                a=texture_points["clay"],
                b=texture_points["sand"],
                c=texture_points["silt"],
                mode="markers",
                marker=dict(size=4, color="lightgray", opacity=0.4),
                name="Horizons",
                hovertemplate="Clay: %{a:.1f}% Sand: %{b:.1f}% Silt: %{c:.1f}%<extra></extra>",
            ),
            row=1, col=2
        )

        # Field-average points (larger, labeled)
        for field_id in soil_sorted["field_id"]:
            field_texture = texture_points[texture_points["field_id"] == field_id]
            if not field_texture.empty:
                clay_avg = field_texture["clay"].mean()
                sand_avg = field_texture["sand"].mean()
                silt_avg = field_texture["silt"].mean()

                fig.add_trace(
                    go.Scatterternary(
                        a=[clay_avg],
                        b=[sand_avg],
                        c=[silt_avg],
                        mode="markers+text",
                        marker=dict(size=12, color="darkblue"),
                        text=[field_id],
                        textposition="top center",
                        name=field_id,
                        hovertemplate=f"<b>{field_id}</b><br>Clay: %{{a:.1f}}% Sand: %{{b:.1f}}% Silt: %{{c:.1f}}%<extra></extra>",
                        showlegend=False,
                    ),
                    row=1, col=2
                )

        # Update ternary axes
        fig.update_ternaries(
            aaxis=dict(title="Clay %"),
            baxis=dict(title="Sand %"),
            caxis=dict(title="Silt %"),
        )

    fig.update_layout(
        title="Soil Health Components & Texture",
        height=550,
        showlegend=True,
        legend=dict(x=0.5, y=-0.1, orientation="h"),
    )

    return fig
