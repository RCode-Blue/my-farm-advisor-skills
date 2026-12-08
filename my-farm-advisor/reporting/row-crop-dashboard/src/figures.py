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


def _visible_texture_average(sub: pd.DataFrame) -> dict:
    """Thickness/component weighted average composition for one field."""
    if "comppct_r" in sub.columns and sub["comppct_r"].notna().any():
        weights = sub["comppct_r"].fillna(sub["comppct_r"].mean())
        wsum = weights.sum()
    else:
        weights, wsum = None, 0.0

    if weights is not None and wsum > 0:
        clay = float((sub["clay"] * weights).sum() / wsum)
        sand = float((sub["sand"] * weights).sum() / wsum)
        silt = float((sub["silt"] * weights).sum() / wsum)
    else:
        clay = float(sub["clay"].mean())
        sand = float(sub["sand"].mean())
        silt = float(sub["silt"].mean())

    total = clay + sand + silt
    if total > 0:
        clay, sand, silt = clay / total * 100, sand / total * 100, silt / total * 100
    return {"clay": clay, "sand": sand, "silt": silt}


def fig_texture_triangle(
    soil_scores: Optional[pd.DataFrame],
    texture_points: Optional[pd.DataFrame],
) -> Optional[go.Figure]:
    """
    USDA soil texture triangle with 12 pastel class polygons.

    The all-fields view shows one farm-wide average marker. Selecting an
    individual field hides every other field and reveals only that field's
    horizon cloud plus its weighted-average position.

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

    palette = [
        "#e6194B", "#3cb44b", "#4363d8", "#f58231", "#911eb4",
        "#42d4f4", "#f032e6", "#9A6324", "#469990", "#808000",
        "#000075", "#800000",
    ]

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

    static_count = len(fig.data)

    # --- Farm-wide average marker (all-fields view) ----------------------------
    farm_avg = _visible_texture_average(texture_points)
    fig.add_trace(
        go.Scatter(
            x=[ternary_to_xy(farm_avg["clay"], farm_avg["silt"])[0]],
            y=[ternary_to_xy(farm_avg["clay"], farm_avg["silt"])[1]],
            mode="markers+text",
            marker=dict(
                size=17,
                color="#1e3a5f",
                line=dict(color="#ffffff", width=1.8),
            ),
            text=["All fields"],
            textposition="top center",
            textfont=dict(size=10, color="#1e3a5f"),
            name="All fields average",
            showlegend=False,
            hovertemplate=(
                f"<b>All fields average</b><br>Clay: {farm_avg['clay']:.1f}%"
                f"  Silt: {farm_avg['silt']:.1f}%  Sand: {farm_avg['sand']:.1f}%"
                "<extra></extra>"
            ),
        )
    )
    static_count += 1

    # --- Per-field horizon clouds and averages ---------------------------------
    field_order = []
    if soil_scores is not None and not soil_scores.empty:
        field_order = list(soil_scores["field_id"])
    else:
        field_order = sorted(texture_points["field_id"].dropna().unique().tolist())

    for i, field_id in enumerate(field_order):
        color = palette[i % len(palette)]
        sub = texture_points[texture_points["field_id"] == field_id]
        if sub.empty:
            fig.add_trace(go.Scatter(x=[], y=[], mode="markers", showlegend=False))
            fig.add_trace(go.Scatter(x=[], y=[], mode="markers", showlegend=False))
            continue

        # Horizon cloud, hidden until this field is selected.
        hx, hy = [], []
        for clay, silt in zip(sub["clay"], sub["silt"]):
            x, y = ternary_to_xy(clay, silt)
            hx.append(x)
            hy.append(y)
        fig.add_trace(
            go.Scatter(
                x=hx,
                y=hy,
                mode="markers",
                marker=dict(size=6, color=color, opacity=0.55),
                name=f"{field_id} horizons",
                visible=False,
                showlegend=False,
                hovertemplate=(
                    f"<b>{field_id}</b><br>Clay: %{{customdata[0]:.0f}}%"
                    "  Silt: %{customdata[1]:.0f}%  Sand: %{customdata[2]:.0f}%"
                    "<extra></extra>"
                ),
                customdata=list(zip(sub["clay"], sub["silt"], sub["sand"])),
            )
        )

        avg = _visible_texture_average(sub)
        fig.add_trace(
            go.Scatter(
                x=[ternary_to_xy(avg["clay"], avg["silt"])[0]],
                y=[ternary_to_xy(avg["clay"], avg["silt"])[1]],
                mode="markers+text",
                marker=dict(
                    size=13,
                    color=color,
                    line=dict(color="#ffffff", width=1.6),
                ),
                text=[field_id],
                textposition="top center",
                textfont=dict(size=9),
                name=field_id,
                showlegend=False,
                hovertemplate=(
                    f"<b>{field_id}</b><br>Clay: {avg['clay']:.1f}%"
                    f"  Silt: {avg['silt']:.1f}%  Sand: {avg['sand']:.1f}%"
                    "<extra></extra>"
                ),
            )
        )

    # --- Dropdown --------------------------------------------------------------
    buttons = []
    all_visible = [True] * static_count
    for _ in field_order:
        all_visible += [False, False]
    buttons.append(
        dict(
            label="All fields (average)",
            method="update",
            args=[{"visible": all_visible}],
        )
    )
    for i, field_id in enumerate(field_order):
        # Hide the farm-wide average; show only this field's cloud + average.
        visible = [True] * (static_count - 1) + [False]
        for j in range(len(field_order)):
            visible += [j == i, j == i]
        buttons.append(
            dict(
                label=field_id,
                method="update",
                args=[{"visible": visible}],
            )
        )

    fig.update_layout(
        title="USDA Soil Texture Triangle",
        height=560,
        margin=dict(t=90, l=10, r=10, b=30),
        xaxis=dict(visible=False, range=[-0.1, 1.1], fixedrange=True),
        yaxis=dict(
            visible=False,
            range=[-0.14, 0.94],
            scaleanchor="x",
            scaleratio=1,
            fixedrange=True,
        ),
        plot_bgcolor="white",
        updatemenus=[
            dict(
                type="dropdown",
                direction="down",
                x=1.0,
                y=1.14,
                xanchor="right",
                yanchor="top",
                showactive=True,
                active=0,
                bgcolor="white",
                bordercolor="#cccccc",
                buttons=buttons,
            )
        ],
    )
    return fig
