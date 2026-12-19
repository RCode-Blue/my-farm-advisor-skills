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

from constraints import STATUS_LABEL
from data_loader import poor_share_strict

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
    # The bar subplot shares the heatmap's field order, so repeating the
    # labels on the right would collide with the colorbar at narrow widths.
    fig.update_yaxes(showticklabels=False, row=1, col=2)
    fig.update_xaxes(title_text="Mean NDVI", row=1, col=2)

    fig.update_layout(
        title="NDVI Variability (2021–2025)",
        height=400 + len(field_ids) * 15,
        showlegend=False,
    )

    return fig


def fig_climate_context(
    fields: list, weather_data: dict, region_config
) -> Optional[go.Figure]:
    """
    Combined growing-season climate chart: precipitation, GDD and heat days.

    Single figure for the Climate Context card:
      - GDD bars on the left axis
      - Heat-day bars on the right axis (offset alongside the GDD bars)
      - Precipitation line on an outer right axis

    Exploratory visual #2: farm-level climate context (not field-level).

    Returns:
        Plotly Figure or None if data missing
    """
    if not weather_data or not fields:
        logger.warning("No weather data for fig_climate_context")
        return None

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
    heat_days = [x.get("heat_days", 0) for x in by_year_sorted]
    gdd_unit = weather_data[sample_field].get("gdd_unit", "°C")

    bar_width = 0.34
    bar_offset = 0.19
    gdd_x = [y - bar_offset for y in years]
    heat_x = [y + bar_offset for y in years]

    fig = go.Figure()

    # Bars: GDD (left axis)
    fig.add_trace(
        go.Bar(
            x=gdd_x,
            y=gdds,
            width=bar_width,
            name=f"Growing Degree Days ({gdd_unit})",
            marker=dict(color="orange"),
            yaxis="y",
            customdata=years,
            hovertemplate="Year %{customdata}: %{y:.0f} " + gdd_unit + "<extra></extra>",
        )
    )

    # Bars: heat days (right axis)
    fig.add_trace(
        go.Bar(
            x=heat_x,
            y=heat_days,
            width=bar_width,
            name="Heat Days (T > 32°C)",
            marker=dict(color="#e74c3c"),
            yaxis="y2",
            customdata=years,
            hovertemplate="Year %{customdata}: %{y:.0f} days<extra></extra>",
        )
    )

    # Line: precipitation (outer right axis)
    fig.add_trace(
        go.Scatter(
            x=years,
            y=precips,
            name="Precipitation (mm)",
            mode="lines+markers",
            line=dict(color="steelblue", width=3),
            marker=dict(size=8, color="white", line=dict(color="steelblue", width=2)),
            yaxis="y3",
            hovertemplate="Year %{x}: %{y:.1f} mm<extra></extra>",
        )
    )

    fig.update_layout(
        title="Growing Season Climate (2021–2025)",
        xaxis=dict(
            title="Year",
            tickmode="array",
            tickvals=years,
            range=[min(years) - 0.65, max(years) + 0.65],
            domain=[0, 0.82],
        ),
        yaxis=dict(
            title=dict(text=f"Growing Degree Days ({gdd_unit})", font=dict(size=11)),
            side="left",
            range=[0, max(gdds) * 1.15],
            dtick=500,
            tickfont=dict(size=11),
        ),
        yaxis2=dict(
            title=dict(text="Heat Days (T > 32°C)", font=dict(size=11)),
            overlaying="y",
            side="right",
            anchor="free",
            position=0.84,
            range=[0, max(heat_days) * 1.15],
            dtick=10,
            tickfont=dict(size=11),
            showgrid=False,
        ),
        yaxis3=dict(
            title=dict(text="Precipitation (mm)", font=dict(size=11)),
            overlaying="y",
            side="right",
            anchor="free",
            position=1.0,
            range=[0, max(precips) * 1.2],
            dtick=100,
            tickfont=dict(size=11),
            showgrid=False,
        ),
        margin=dict(l=60, r=85, t=85, b=135),
        hovermode="x unified",
        height=430,
        legend=dict(orientation="h", yanchor="top", y=-0.34, xanchor="center", x=0.5),
    )

    return fig


def _ring_centroid(ring):
    """Return (lon, lat, abs_area) for a closed ring using the shoelace formula."""
    if not ring or len(ring) < 3:
        return None
    area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i][0], ring[i][1]
        x1, y1 = ring[i + 1][0], ring[i + 1][1]
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area) < 1e-12:
        xs = [point[0] for point in ring]
        ys = [point[1] for point in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    area *= 0.5
    return cx / (6.0 * area), cy / (6.0 * area), abs(area)


def _geometry_centroid(geometry):
    """Approximate a polygon/multipolygon centroid in lon/lat for labels."""
    if not geometry:
        return None
    gtype = geometry.get("type")
    coords = geometry.get("coordinates")
    if gtype == "Polygon":
        rings = [coords[0]] if coords else []
    elif gtype == "MultiPolygon":
        rings = [poly[0] for poly in coords if poly and poly[0]]
    else:
        return None

    best = None
    for ring in rings:
        item = _ring_centroid(ring)
        if item is None:
            continue
        if best is None or item[2] > best[2]:
            best = item
    return (best[0], best[1]) if best else None


def fig_field_map(
    fields: list,
    boundaries: dict,
    soil_scores: pd.DataFrame,
    risk_scores: pd.DataFrame,
    region_config,
    constraints: Optional[pd.DataFrame] = None,
    drainage_profiles: Optional[dict] = None,
    story: Optional[dict] = None,
) -> Optional[go.Figure]:
    """
    Geospatial choropleth of fields, defaulting to the story variable.

    The default layer is the variable the grower headline is about (drainage
    share or the top fertility limit), with SSURGO Suitability and the analyst
    Field Risk Index available as toggles. Field IDs are drawn at polygon
    centroids so the map is readable without hovering.
    """
    if not boundaries or soil_scores is None or risk_scores is None:
        logger.warning("Missing boundaries or scores for fig_field_map")
        return None

    story = story or {
        "key": "suitability",
        "column": None,
        "status_column": None,
        "label": "SSURGO Suitability (custom)",
        "unit": "",
        "digits": 0,
        "zmin": 0.0,
        "zmax": 100.0,
        "colorscale": "Greens",
    }
    story_label = story.get("label", "Soil story")
    story_digits = int(story.get("digits", 0))
    story_unit = story.get("unit", "")
    story_fmt = f"%{{z:.{story_digits}f}}"

    # Merge scores
    scores_merged = soil_scores[["field_id", "suitability_score", "suitability_category"]].copy()
    scores_merged = scores_merged.merge(
        risk_scores[["field_id", "risk_score", "risk_rank"]],
        on="field_id"
    )
    scores_by_field = {
        row.field_id: row for row in scores_merged.itertuples()
    }
    constraints_by_field = {}
    if constraints is not None and not constraints.empty:
        constraints_by_field = {
            row.field_id: row for row in constraints.itertuples()
        }

    # Build GeoJSON FeatureCollection with story values and labels.
    features = []
    label_lon = []
    label_lat = []
    label_text = []
    for field_id, geojson in boundaries.items():
        if geojson is None or "features" not in geojson:
            continue
        field_scores = scores_by_field.get(field_id)
        if field_scores is None:
            continue

        constraint_row = constraints_by_field.get(field_id)
        profile = (drainage_profiles or {}).get(field_id)

        if story.get("key") == "drainage":
            share = poor_share_strict(profile)
            story_value = None if share is None else share * 100.0
        elif story.get("key") == "suitability":
            story_value = float(field_scores.suitability_score)
        else:
            story_value = None
            column = story.get("column")
            if constraint_row is not None and column:
                story_value = getattr(constraint_row, column, None)
                try:
                    story_value = (
                        None if story_value is None else float(story_value)
                    )
                except (TypeError, ValueError):
                    story_value = None

        status = ""
        status_column = story.get("status_column")
        if constraint_row is not None and status_column:
            status = getattr(constraint_row, status_column, "") or ""
            status = STATUS_LABEL.get(status, status) if status else ""

        for feature in geojson.get("features", []):
            props = feature.get("properties", {})
            props.update({
                "field_id": field_id,
                "suitability_score": float(field_scores.suitability_score),
                "suitability_category": field_scores.suitability_category,
                "risk_score": float(field_scores.risk_score),
                "risk_rank": int(field_scores.risk_rank),
                "story_value": story_value,
                "story_status": status,
            })
            feature["properties"] = props
            features.append(feature)

        centroid = _geometry_centroid(geojson["features"][0].get("geometry"))
        if centroid:
            label_lon.append(centroid[0])
            label_lat.append(centroid[1])
            label_text.append(field_id)

    if not features:
        logger.warning("No features to map")
        return None

    merged_geojson = {"type": "FeatureCollection", "features": features}

    field_ids = [f["properties"]["field_id"] for f in features]
    story_vals = [f["properties"]["story_value"] for f in features]
    story_status = [f["properties"]["story_status"] for f in features]
    risk_vals = [f["properties"]["risk_score"] for f in features]
    risk_ranks = [f["properties"]["risk_rank"] for f in features]
    suitability_vals = [f["properties"]["suitability_score"] for f in features]
    suitability_cats = [f["properties"]["suitability_category"] for f in features]

    fig = go.Figure()

    # 0) Story layer: the headline variable, visible by default.
    fig.add_trace(
        go.Choropleth(
            geojson=merged_geojson,
            featureidkey="properties.field_id",
            locations=field_ids,
            z=story_vals,
            customdata=[[s] for s in story_status],
            colorscale=story.get("colorscale", "Blues"),
            zmin=story.get("zmin"),
            zmax=story.get("zmax"),
            marker_line_width=1.5,
            marker_line_color="#ffffff",
            colorbar=dict(title=story_label),
            hovertemplate=(
                "<b>%{location}</b><br>" + story_label + ": " + story_fmt
                + story_unit + " (%{customdata[0]})<extra></extra>"
            ),
            name=story_label,
            meta=dict(unit=story_unit, digits=story_digits, custom="status"),
            visible=True,
        )
    )

    # 1) SSURGO Suitability. Skip when the story layer already is suitability,
    # otherwise the dropdown gets two identical suitability entries.
    trace_roles = ["story"]
    if story.get("key") != "suitability":
        fig.add_trace(
            go.Choropleth(
                geojson=merged_geojson,
                featureidkey="properties.field_id",
                locations=field_ids,
                z=suitability_vals,
                customdata=[[c] for c in suitability_cats],
                colorscale="Greens",
                zmin=0, zmax=100,
                marker_line_width=1.5,
                marker_line_color="#ffffff",
                colorbar=dict(title="Suitability", tickvals=[0, 25, 50, 75, 100]),
                hovertemplate="<b>%{location}</b><br>SSURGO suitability: %{z:.1f} (%{customdata[0]}) <extra></extra>",
                name="SSURGO Suitability",
                meta=dict(unit="", digits=1, custom="category"),
                visible=False,
            )
        )
        trace_roles.append("suitability")

    # 2) Analyst Field Risk Index (never the default).
    fig.add_trace(
        go.Choropleth(
            geojson=merged_geojson,
            featureidkey="properties.field_id",
            locations=field_ids,
            z=risk_vals,
            customdata=[[r] for r in risk_ranks],
            colorscale="Reds",
            zmin=0, zmax=100,
            marker_line_width=1.5,
            marker_line_color="#ffffff",
            colorbar=dict(title="Risk Score", tickvals=[0, 25, 50, 75, 100]),
            hovertemplate="<b>%{location}</b><br>Risk: %{z:.1f} (rank %{customdata[0]}) <extra></extra>",
            name="Field Risk Index",
            meta=dict(unit="", digits=1, custom="rank"),
            visible=False,
        )
    )
    trace_roles.append("risk")

    # 3) Field labels, always on so fields are readable without hovering.
    fig.add_trace(
        go.Scattergeo(
            lon=label_lon,
            lat=label_lat,
            text=label_text,
            mode="text",
            textfont=dict(size=10, color="#1e3a5f"),
            hoverinfo="skip",
            showlegend=False,
            name="Field labels",
            visible=True,
        )
    )
    trace_roles.append("labels")

    def _visibility(active_role):
        return [role in (active_role, "labels") for role in trace_roles]

    buttons = [
        dict(
            label=story_label,
            method="update",
            args=[{"visible": _visibility("story")}, {"title": story_label}],
        ),
    ]
    if "suitability" in trace_roles:
        buttons.append(dict(
            label="SSURGO Suitability (custom)",
            method="update",
            args=[
                {"visible": _visibility("suitability")},
                {"title": "SSURGO Suitability (custom; higher = better)"},
            ],
        ))
    buttons.append(dict(
        label="Field Risk Index (analyst)",
        method="update",
        args=[
            {"visible": _visibility("risk")},
            {"title": "Field Risk Index (analyst; higher = more attention)"},
        ],
    ))

    fig.update_layout(
        updatemenus=[
            dict(
                type="dropdown",
                direction="down",
                x=0.01, y=0.99,
                buttons=buttons,
            )
        ],
        title=story_label,
        geo=dict(
            fitbounds="geojson",
            showland=True,
            landcolor="#f2f2f2",
            showcountries=False,
            showcoastlines=False,
            showframe=False,
            bgcolor="white",
        ),
        height=600,
        margin=dict(l=0, r=0, t=60, b=0),
    )

    return fig


def fig_soil_comparison(
    fields: list, soil_scores: pd.DataFrame
) -> Optional[go.Figure]:
    """
    Field SSURGO Suitability: threshold-based category stacked bars.

    Horizontal stacked bars show each field's category distribution across
    soil components: Organic Matter, AWC, CEC, drainage, pH, and erosion.
    Categories are good (green), acceptable (yellow), poor (red).

    Returns:
        Plotly Figure or None if soil data missing
    """
    if soil_scores is None or soil_scores.empty:
        logger.warning("No soil scores for fig_soil_comparison")
        return None

    soil_sorted = soil_scores.sort_values("suitability_score", ascending=True).copy()

    components = [
        ("OM", "om_category"),
        ("AWC", "aws_category"),
        ("CEC", "cec_category"),
        ("Drain", "drainage_category"),
        ("pH", "ph_category"),
        ("Ero", "erosion_category"),
    ]
    
    # Category colors: good (green), acceptable (yellow), poor (red)
    category_colors = {
        "good": "#2ca02c",
        "acceptable": "#ffc000",
        "poor": "#d62728",
        "unknown": "#cccccc",
    }

    fig = go.Figure()
    
    # For each category, add a trace showing the count per field
    for category, color in [("good", category_colors["good"]), 
                             ("acceptable", category_colors["acceptable"]),
                             ("poor", category_colors["poor"])]:
        counts = []
        for _, row in soil_sorted.iterrows():
            count = sum(1 for name, col in components if row[col] == category)
            counts.append(count)
        
        fig.add_trace(
            go.Bar(
                y=soil_sorted["field_id"],
                x=counts,
                name=category.capitalize(),
                marker=dict(color=color),
                orientation="h",
                hovertemplate="%{y}<br>" + category.capitalize() + ": %{x} components<extra></extra>",
            )
        )

    fig.update_layout(
        title="SSURGO Suitability: Component Categories",
        barmode="stack",
        height=460,
        xaxis_title="Number of Components",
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
    {"key": "topsoil", "label": "Topsoil (0–15 cm)", "max_cm": 15.0},
    {"key": "root", "label": "Root zone (0–60 cm)", "max_cm": 60.0},
    {"key": "control", "label": "Control section (0–100 cm)", "max_cm": 100.0},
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

    top = df["top_cm"].clip(lower=0)
    if depth_max is None:
        bottom = df["bottom_cm"]
    else:
        bottom = df["bottom_cm"].clip(upper=depth_max)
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

    Returns ``{field_id: (top_cm, kind)}``. Used to cap texture windows at the
    effective rooting depth instead of a nominal 60/100 cm.
    """
    if soil_restrictions is None or soil_restrictions.empty:
        return {}
    if not {"field_id", "top_cm"}.issubset(soil_restrictions.columns):
        return {}

    df = soil_restrictions.dropna(subset=["field_id", "top_cm"]).copy()
    df["top_cm"] = pd.to_numeric(df["top_cm"], errors="coerce")
    df = df.dropna(subset=["top_cm"])
    df = df[df["top_cm"] > 0]
    if df.empty:
        return {}

    caps = {}
    for field_id, sub in df.groupby("field_id"):
        row = sub.loc[sub["top_cm"].idxmin()]
        kind = row.get("kind")
        caps[str(field_id)] = (
            float(row["top_cm"]),
            str(kind) if pd.notna(kind) else "",
        )
    return caps


def _effective_depth(
    window_max: Optional[float], cap: Optional[tuple]
) -> tuple:
    """Return (effective depth, cap depth, cap kind) for a window."""
    if not cap:
        return window_max, None, None
    cap_cm, kind = cap
    if window_max is None or cap_cm < window_max:
        return cap_cm, cap_cm, kind
    return window_max, None, None


def _clip_depth(df: pd.DataFrame, depth_max: Optional[float]) -> pd.DataFrame:
    """Clip a horizon frame to a depth without mutating the source."""
    out = df.copy()
    if depth_max is not None:
        out["bottom_cm"] = pd.to_numeric(
            out["bottom_cm"], errors="coerce"
        ).clip(upper=depth_max)
    return out


def _depth_band(top_cm: float) -> str:
    if top_cm < 15:
        return "0-15"
    if top_cm < 60:
        return "15-60"
    return "60+"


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

    d["top_cm"] = pd.to_numeric(d["top_cm"], errors="coerce").fillna(0.0)
    d["bottom_cm"] = pd.to_numeric(d["bottom_cm"], errors="coerce")
    d["thickness_cm"] = (d["bottom_cm"] - d["top_cm"]).clip(lower=0)
    d = d[d["thickness_cm"] > 0]
    if d.empty:
        return []

    d["_tkey"] = list(
        zip(d["clay"].round(1), d["silt"].round(1), d["sand"].round(1))
    )

    points = []
    for _, group in d.groupby("_tkey", sort=False):
        thickness = float(group["thickness_cm"].sum())
        if thickness <= 0:
            continue
        clay = float(group["clay"].iloc[0])
        silt = float(group["silt"].iloc[0])
        sand = float(group["sand"].iloc[0])
        midpoint = (group["top_cm"] + group["bottom_cm"]) / 2.0
        weighted_mid = float(
            (midpoint * group["thickness_cm"]).sum() / thickness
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
                    f"{float(group['top_cm'].min()):.0f}"
                    f"–{float(group['bottom_cm'].max()):.0f} cm span"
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
        if {"top_cm", "bottom_cm"}.issubset(soil_horizons.columns):
            return soil_horizons
    proxy = texture_points.copy()
    proxy["top_cm"] = 0.0
    proxy["bottom_cm"] = 1.0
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
            effective, cap_cm, cap_kind = _effective_depth(window["max_cm"], cap)
            clipped = _clip_depth(sub, effective)
            aggregate = _texture_aggregate(clipped, None)
            if aggregate is not None:
                aggregate["texture_class"] = classify(
                    aggregate["clay"], aggregate["silt"], aggregate["sand"]
                )
                aggregate["depth_cm"] = effective
                aggregate["cap_cm"] = cap_cm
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
            aggregate["depth_cm"] = window["max_cm"]
            aggregate["cap_cm"] = None
            aggregate["cap_kind"] = None
            aggregate["capped_fields"] = sum(
                1
                for field_id in field_order
                if (detail["fields"][field_id].get(window["key"]) or {}).get("cap_cm")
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


def _constraint_cell_text(key: str, value) -> str:
    """Format a raw indicator value for a heatmap cell."""
    if value is None:
        return "-"
    try:
        if pd.isna(value):
            return "-"
    except (TypeError, ValueError):
        pass
    if key == "organic_matter":
        return f"{float(value):.1f}%"
    if key == "available_water":
        return f"{float(value):.0f} cm"
    if key == "cec":
        return f"{float(value):.1f} cmol(+)/kg"
    if key == "ph":
        return f"{float(value):.2f}"
    if key == "bulk_density":
        return f"{float(value):.2f}"
    return str(value)


def fig_constraint_heatmap(constraints) -> Optional[go.Figure]:
    """
    Transparent field × indicator constraint heatmap.

    Cells are rated against documented thresholds (adequate / watch /
    constraint). Values are raw SSURGO estimates; no weights or composite
    score are applied.
    """
    from constraints import INDICATOR_SPECS, STATUS_LABEL, STATUS_SCORE, UNKNOWN

    if constraints is None or constraints.empty:
        logger.warning("No constraint data for fig_constraint_heatmap")
        return None

    df = constraints.sort_values(
        ["constraint_count", "watch_count", "field_id"],
        ascending=[True, True, True],
    ).copy()

    labels = [spec["label"] for spec in INDICATOR_SPECS]
    z_values = []
    cell_text = []
    custom = []
    for _, row in df.iterrows():
        z_row = []
        text_row = []
        custom_row = []
        for spec in INDICATOR_SPECS:
            status = row.get(spec["status_col"], UNKNOWN)
            z_row.append(STATUS_SCORE.get(status))
            text_row.append(_constraint_cell_text(spec["key"], row.get(spec["value_col"])))
            custom_row.append(
                [STATUS_LABEL.get(status, "No data"), spec["good"], spec["watch"], spec["constraint"]]
            )
        z_values.append(z_row)
        cell_text.append(text_row)
        custom.append(custom_row)

    fig = go.Figure(
        go.Heatmap(
            z=z_values,
            x=labels,
            y=df["field_id"].tolist(),
            text=cell_text,
            customdata=custom,
            colorscale=[
                [0.0, "#2e7d32"],
                [0.5, "#f9a825"],
                [1.0, "#c62828"],
            ],
            zmin=0,
            zmax=2,
            xgap=2,
            ygap=2,
            texttemplate="%{text}",
            textfont=dict(size=11, color="#111"),
            colorbar=dict(
                title="Rating",
                tickvals=[0, 1, 2],
                ticktext=["Adequate", "Watch", "Constraint"],
                len=0.65,
            ),
            hovertemplate=(
                "<b>%{y}</b><br>%{x}: %{text}<br>"
                "Rating: %{customdata[0]}<br>"
                "Adequate: %{customdata[1]}<br>"
                "Watch: %{customdata[2]}<br>"
                "Constraint: %{customdata[3]}<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        title="SSURGO Soil Constraints (documented thresholds, no weighting)",
        height=max(320, 36 * len(df) + 130),
        margin=dict(t=80, l=10, r=10, b=40),
        xaxis=dict(side="top"),
        yaxis=dict(autorange="reversed"),
        plot_bgcolor="white",
    )
    return fig


# ---------------------------------------------------------------------------
# Field brief figures
# ---------------------------------------------------------------------------
BRIEF_BLUE = "#257de0"
BRIEF_ORANGE = "#f47230"
BRIEF_GRAY = "#a3a3a3"
BRIEF_INK = "#666666"
BRIEF_GRID = "#e7e7e7"

DRAINAGE_ORDER = [
    ("Very poorly drained", "#1f4e79"),
    ("Poorly drained", "#3b7dbf"),
    ("Somewhat poorly drained", "#8fbce6"),
    ("Moderately well drained", "#d9c79e"),
    ("Well drained", "#b0894f"),
]


def _brief_layout(fig: go.Figure, height: int) -> None:
    fig.update_layout(
        height=height,
        margin=dict(t=10, l=10, r=10, b=10),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(size=12, color=BRIEF_INK),
        showlegend=False,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=BRIEF_GRID)
    fig.update_yaxes(gridcolor=BRIEF_GRID, zeroline=False, showline=False)


def fig_brief_season(brief: Optional[dict]) -> Optional[go.Figure]:
    """Farm-average NDVI by season (top) and growing-season rainfall (bottom)."""
    season = (brief or {}).get("season")
    if not season or not season.get("rows"):
        return None
    rows = season["rows"]
    years = [str(r["year"]) for r in rows]
    has_rain = any(r.get("precip_mm") is not None for r in rows)

    fig = make_subplots(
        rows=2 if has_rain else 1,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.14,
        row_heights=[0.58, 0.42] if has_rain else [1.0],
        subplot_titles=(
            ("Farm-average canopy (NDVI)", "Growing-season rainfall (mm)")
            if has_rain else ("Farm-average canopy (NDVI)",)
        ),
    )
    fig.add_trace(
        go.Scatter(
            x=years + years[::-1],
            y=[r["ndvi_max"] for r in rows] + [r["ndvi_min"] for r in rows][::-1],
            fill="toself",
            fillcolor="rgba(37,125,224,0.10)",
            mode="lines",
            line=dict(width=0),
            hoverinfo="skip",
        ),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=years,
            y=[r["ndvi_mean"] for r in rows],
            mode="lines+markers+text",
            text=[f"{r['ndvi_mean']:.2f}" for r in rows],
            textposition="top center",
            line=dict(color=BRIEF_BLUE, width=2.5),
            marker=dict(size=9, color=BRIEF_BLUE, line=dict(color="white", width=2)),
            customdata=[[r["ndvi_min"], r["ndvi_max"]] for r in rows],
            hovertemplate=(
                "%{x}: farm average %{y:.2f}<br>"
                "fields %{customdata[0]:.2f}–%{customdata[1]:.2f}<extra></extra>"
            ),
        ),
        row=1, col=1,
    )
    if has_rain:
        fig.add_trace(
            go.Bar(
                x=years,
                y=[r.get("precip_mm") for r in rows],
                marker_color=[BRIEF_BLUE if r.get("highlight") else BRIEF_GRAY for r in rows],
                text=[f"{r['precip_mm']:.0f}" if r.get("precip_mm") is not None else "" for r in rows],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x}: %{y:.0f} mm<extra></extra>",
            ),
            row=2, col=1,
        )
    _brief_layout(fig, 380 if has_rain else 240)
    fig.update_layout(margin=dict(t=30, l=10, r=10, b=10))
    fig.update_annotations(font=dict(size=13, color="#333"), x=0, xanchor="left")
    lo = min(r["ndvi_min"] for r in rows)
    hi = max(r["ndvi_max"] for r in rows)
    pad = (hi - lo) * 0.25 or 0.05
    fig.update_yaxes(range=[lo - pad, hi + pad], tickformat=".2f", row=1, col=1)
    if has_rain:
        top = max(r.get("precip_mm") or 0 for r in rows)
        fig.update_yaxes(range=[0, top * 1.25], row=2, col=1)
    return fig


def fig_brief_drainage_loss(brief: Optional[dict]) -> Optional[go.Figure]:
    """Poorly drained share against wet-year canopy loss, one dot per field."""
    drainage = (brief or {}).get("drainage")
    rows = [
        r for r in (brief or {}).get("fields", [])
        if r.get("poor_share") is not None and r.get("drop") is not None
    ]
    if not drainage or len(rows) < 2:
        return None
    year = drainage["drop_year"]

    fig = go.Figure()
    for highlighted in (False, True):
        members = [r for r in rows if bool(r.get("highlight")) == highlighted]
        if not members:
            continue
        fig.add_trace(
            go.Scatter(
                x=[r["poor_share"] * 100 for r in members],
                y=[r["drop"] for r in members],
                mode="markers+text" if highlighted else "markers",
                text=[r["field_id"] for r in members],
                textposition="middle left",
                textfont=dict(color="#333"),
                marker=dict(
                    size=14 if highlighted else 11,
                    color=BRIEF_ORANGE if highlighted else BRIEF_GRAY,
                    line=dict(color="white", width=2),
                ),
                hovertemplate=(
                    "<b>%{text}</b><br>%{x:.0f}% poorly or very poorly drained<br>"
                    f"NDVI {year - 1}→{year}: " + "−%{y:.3f}<extra></extra>"
                ),
            )
        )
    _brief_layout(fig, 320)
    xs = [r["poor_share"] * 100 for r in rows]
    fig.update_xaxes(
        title="Poorly or very poorly drained (% of field)",
        range=[max(0, min(xs) - 12), min(100, max(xs) + 6)],
        showgrid=True, gridcolor=BRIEF_GRID,
    )
    top = max(r["drop"] for r in rows)
    fig.update_yaxes(
        title=f"NDVI drop {year - 1} to {year}", tickformat=".2f",
        range=[min(0, min(r["drop"] for r in rows)), top * 1.15 if top > 0 else 0.05],
    )
    return fig


def fig_brief_drainage_mix(brief: Optional[dict]) -> Optional[go.Figure]:
    """Stacked area-weighted drainage composition per field, wettest at top."""
    rows = [r for r in (brief or {}).get("fields", []) if r.get("drainage_mix")]
    if not rows:
        return None
    rows = sorted(rows, key=lambda r: r.get("poor_share") or 0)
    field_ids = [r["field_id"] for r in rows]

    fig = go.Figure()
    for label, color in DRAINAGE_ORDER:
        values = []
        for r in rows:
            mix = {m["class"]: m["pct"] for m in r["drainage_mix"]}
            values.append(mix.get(label, 0.0))
        fig.add_trace(
            go.Bar(
                y=field_ids,
                x=values,
                orientation="h",
                name=label,
                marker_color=color,
                hovertemplate="%{y}: %{x:.0f}% " + label.lower() + "<extra></extra>",
            )
        )
    fig.add_vline(x=50, line_dash="dot", line_color="#555")
    fig.update_layout(
        barmode="stack",
        height=max(320, 30 * len(rows) + 120),
        margin=dict(t=10, l=10, r=10, b=10),
        xaxis=dict(title="Share of field area (%)", range=[0, 100]),
        legend=dict(orientation="h", y=-0.2, traceorder="normal"),
        plot_bgcolor="white",
    )
    return fig


# ---------------------------------------------------------------------------
# Grower brief: Trends + KPIs figures
# ---------------------------------------------------------------------------
TRENDS_OLIVE = "#6b7f3a"
TRENDS_OLIVE_DARK = "#4f6b2a"
TRENDS_CREAM = "#faf9f5"
TRENDS_GRID = "#e6e3d8"


def _trends_layout(fig: go.Figure, height: int) -> None:
    fig.update_layout(
        height=height,
        margin=dict(t=10, l=6, r=6, b=6),
        plot_bgcolor=TRENDS_CREAM,
        paper_bgcolor=TRENDS_CREAM,
        font=dict(size=12, color="#4a4a45"),
        showlegend=False,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=TRENDS_GRID)
    fig.update_yaxes(gridcolor=TRENDS_GRID, zeroline=False, showline=False)


def fig_trends_canopy(brief: Optional[dict]) -> Optional[go.Figure]:
    """Farm-average canopy by season for the Trends + KPIs card."""
    rows = ((brief or {}).get("season") or {}).get("rows") or []
    if len(rows) < 2:
        return None
    years = [str(r["year"]) for r in rows]
    values = [r["ndvi_mean"] for r in rows]

    fig = go.Figure(
        go.Scatter(
            x=years,
            y=values,
            mode="lines+markers",
            line=dict(color=TRENDS_OLIVE_DARK, width=2.5, shape="spline", smoothing=0.4),
            marker=dict(size=9, color=TRENDS_OLIVE_DARK, line=dict(color=TRENDS_CREAM, width=2)),
            fill="tozeroy",
            fillcolor="rgba(107,127,58,0.10)",
            hovertemplate="%{x}: canopy %{y:.2f}<extra></extra>",
        )
    )
    _trends_layout(fig, 210)
    lo = min(values)
    hi = max(values)
    pad = (hi - lo) * 0.35 or 0.05
    fig.update_yaxes(range=[max(0, lo - pad), hi + pad], tickformat=".2f", nticks=4)
    fig.update_xaxes(tickfont=dict(size=11), range=[-0.35, len(years) - 0.65])
    return fig


def fig_trends_rain(brief: Optional[dict]) -> Optional[go.Figure]:
    """Growing-season rainfall by season, latest at top, for the Trends card."""
    rows = ((brief or {}).get("season") or {}).get("rows") or []
    rows = [r for r in rows if r.get("precip_mm") is not None]
    if len(rows) < 2:
        return None
    rows = sorted(rows, key=lambda r: r["year"])
    years = [str(r["year"]) for r in rows]
    values = [r["precip_mm"] for r in rows]
    colors = [TRENDS_OLIVE_DARK if r.get("highlight") else TRENDS_OLIVE for r in rows]

    fig = go.Figure(
        go.Bar(
            y=years,
            x=values,
            orientation="h",
            marker_color=colors,
            text=[f"{v:.0f}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:.0f} mm<extra></extra>",
        )
    )
    _trends_layout(fig, 230)
    fig.update_xaxes(range=[0, max(values) * 1.2], title="mm", showgrid=True, gridcolor=TRENDS_GRID)
    fig.update_yaxes(tickfont=dict(size=11))
    return fig


# ============================================================================
# FARM-SPECIFIC FIGURE BUILDERS (IA, IL, NE)
# ============================================================================

IA_TIER_COLORS = {
    "High": "#c0392b",
    "Medium": "#d68910",
    "Monitor": TRENDS_OLIVE,
    "Benchmark": "#2e7d32",
}


def fig_ia_drainage_share(farm_story: dict) -> Optional[go.Figure]:
    """
    Iowa: poorly drained share by field, sorted, tiered, with a 65% threshold.

    The bar is the SSURGO area share of poorly + very poorly drained classes.
    Tier colors come from the story builder so the chart matches the actions.
    """
    if not farm_story or farm_story.get("story_type") != "ia_drainage":
        return None

    rows = [
        row for row in (farm_story.get("fields") or [])
        if row.get("poor_share") is not None
    ]
    if not rows:
        return None

    # Ascending order keeps the highest share at the top of a horizontal bar.
    rows = sorted(rows, key=lambda row: row["poor_share"])
    field_ids = [row["field_id"] for row in rows]
    values = [row["poor_share"] * 100 for row in rows]
    colors = [IA_TIER_COLORS.get(row.get("tier"), TRENDS_OLIVE) for row in rows]

    fig = go.Figure(
        go.Bar(
            x=values,
            y=field_ids,
            orientation="h",
            marker_color=colors,
            text=[f"{value:.0f}%" for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:.0f}% poorly drained<extra></extra>",
        )
    )
    _trends_layout(fig, max(300, 27 * len(rows) + 40))
    fig.update_xaxes(
        range=[0, 100],
        title="Share of field area (%)",
        showgrid=True,
        gridcolor=TRENDS_GRID,
    )
    fig.update_yaxes(tickfont=dict(size=11))
    fig.add_vline(x=65, line_dash="dot", line_color="#8a3b2e", line_width=1)
    return fig


def fig_ia_rainfall_trend(farm_story: dict) -> Optional[go.Figure]:
    """Iowa: growing-season rainfall by year, wet years highlighted."""
    if not farm_story or farm_story.get("story_type") != "ia_drainage":
        return None

    rows = farm_story.get("rainfall") or []
    if len(rows) < 2:
        return None

    rows = sorted(rows, key=lambda row: row["year"])
    years = [str(row["year"]) for row in rows]
    values = [row["precip_mm"] for row in rows]
    colors = [
        TRENDS_OLIVE_DARK if row.get("highlight") else "#a9b57a"
        for row in rows
    ]

    fig = go.Figure(
        go.Bar(
            x=years,
            y=values,
            marker_color=colors,
            text=[f"{value:.0f}" for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}: %{y:.0f} mm<extra></extra>",
        )
    )
    _trends_layout(fig, 240)
    fig.update_xaxes(tickfont=dict(size=11))
    fig.update_yaxes(
        range=[0, max(values) * 1.25],
        title="mm",
        showgrid=True,
        gridcolor=TRENDS_GRID,
    )
    return fig


def fig_ia_peak_canopy_2024(farm_story: dict) -> Optional[go.Figure]:
    """
    Iowa: 2024 peak canopy by field, corn only.

    Peak canopy is the mean of each 2024 Landsat scene's 95th-percentile NDVI.
    Same-sensor scenes share overpass dates across fields, so this is a valid
    within-season comparison; it is screening evidence, not yield.
    """
    if not farm_story or farm_story.get("story_type") != "ia_drainage":
        return None

    peak_year = farm_story.get("peak_year", 2024)
    rows = [
        row for row in (farm_story.get("fields") or [])
        if row.get("crop_2024") == "corn" and row.get("peak_ndvi_2024") is not None
    ]
    if len(rows) < 2:
        return None

    # Descending order keeps the lowest canopy (the scouting priority) at top.
    rows = sorted(rows, key=lambda row: -row["peak_ndvi_2024"])
    field_ids = [row["field_id"] for row in rows]
    values = [row["peak_ndvi_2024"] for row in rows]
    colors = [IA_TIER_COLORS.get(row.get("tier"), TRENDS_OLIVE) for row in rows]

    fig = go.Figure(
        go.Bar(
            x=values,
            y=field_ids,
            orientation="h",
            marker_color=colors,
            text=[f"{value:.3f}" for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=(
                f"%{{y}}: %{{x:.3f}} peak NDVI ({peak_year} corn)<extra></extra>"
            ),
        )
    )
    _trends_layout(fig, max(260, 27 * len(rows) + 40))
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.35 or 0.02
    fig.update_xaxes(
        range=[max(0, lo - pad), hi + pad],
        title="Peak NDVI (mean of scene 95th percentile)",
        showgrid=True,
        gridcolor=TRENDS_GRID,
    )
    fig.update_yaxes(tickfont=dict(size=11))
    return fig



def fig_il_field_water_risk(farm_story: dict) -> Optional[go.Figure]:
    """
    Illinois: Field water risk grid.
    Red (declining), Yellow (stable), Green (improving).
    """
    if not farm_story or farm_story.get('story_type') != 'il_water_management':
        return None
    
    declining_fields = farm_story.get('declining_fields', [])
    field_trend = farm_story.get('field_trend', {})
    
    if not declining_fields:
        return None
    
    # Categorize all fields
    all_fields = set(field_trend.keys())
    declining_set = set(declining_fields)
    improving = [f for f in all_fields if field_trend.get(f, 0) > 0.005]
    stable = [f for f in all_fields if f not in declining_set and f not in improving]
    
    # Build data
    categories = ['Declining\n(High Risk)', 'Stable', 'Improving']
    counts = [len(declining_set), len(stable), len(improving)]
    colors = ['#d73027', '#fee08b', '#1a9850']
    
    # Create subtext with field names
    field_text = [
        '<br>'.join(sorted(declining_fields)[:5]),  # Show top 5
        '<br>'.join(sorted(stable)[:5]) if stable else 'None',
        '<br>'.join(sorted(improving)[:5]) if improving else 'None',
    ]
    
    fig = go.Figure(
        go.Bar(
            x=categories,
            y=counts,
            marker_color=colors,
            text=[f'{c}' for c in counts],
            textposition='outside',
            hovertemplate='<b>%{x}</b><br>Fields: %{y}<extra></extra>',
        )
    )
    
    fig.update_layout(
        title='Field Water Risk Status',
        xaxis_title='Risk Category',
        yaxis_title='Number of Fields',
        height=350,
        showlegend=False,
        hovermode='closest',
    )
    
    return fig


NE_DROUGHT = "#c0392b"
NE_MUTED = "#a9b57a"
NE_CORN = "#4575b4"
NE_SOY_COLORS = ["#d68910", "#8e44ad", "#16a085", "#2471a3"]


def fig_ne_canopy_stability(farm_story: dict) -> Optional[go.Figure]:
    """
    Nebraska: farm-mean canopy range across seasons, drought year highlighted.

    Shows the main finding: all seasons converge near the same peak (~0.91 NDVI)
    even though growing-season rainfall ranged from 366 to 618 mm. The five
    seasons are collapsed to a min–max envelope so the 2022 signal stands out.
    """
    if not farm_story or farm_story.get("story_type") != "ne_canopy_stability":
        return None
    trajectories = farm_story.get("trajectories") or {}
    if len(trajectories) < 2:
        return None
    lag_year = farm_story.get("lag_year")

    # Build a shared DOY grid and an envelope across all seasons. Individual
    # seasons are reduced to their min/max so the story stays legible; the lag
    # year is then drawn bold on top.
    series_by_year = {}
    grid = set()
    for year, points in trajectories.items():
        ordered = sorted(points, key=lambda p: p["doy"])
        xs = [p["doy"] for p in ordered]
        ys = [p["ndvi"] for p in ordered]
        if len(xs) < 2:
            continue
        series_by_year[year] = (xs, ys)
        grid.update(xs)
    if len(series_by_year) < 2:
        return None
    grid = sorted(grid)

    low, high = [], []
    for doy in grid:
        values = [
            float(np.interp(doy, xs, ys))
            for xs, ys in series_by_year.values()
            if xs[0] <= doy <= xs[-1]
        ]
        low.append(min(values) if values else None)
        high.append(max(values) if values else None)

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=grid, y=low,
            mode="lines", line=dict(width=0),
            hoverinfo="skip", showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=grid, y=high,
            mode="lines", line=dict(width=0),
            fill="tonexty", fillcolor="rgba(138, 143, 106, 0.20)",
            name=f"{min(series_by_year)}–{max(series_by_year)} range",
            customdata=low,
            hovertemplate=(
                "Season range · DOY %{x}<br>"
                "NDVI %{customdata:.3f}–%{y:.3f}<extra></extra>"
            ),
        )
    )

    highlight = series_by_year.get(lag_year)
    if highlight:
        xs, ys = highlight
        fig.add_trace(
            go.Scatter(
                x=xs, y=ys,
                mode="lines+markers",
                name=str(lag_year),
                line=dict(color=NE_DROUGHT, width=3.2),
                marker=dict(size=6, color=NE_DROUGHT),
                hovertemplate=f"{lag_year} · DOY %{{x}}<br>NDVI %{{y:.3f}}<extra></extra>",
            )
        )

    # Add heat-window band for the lag year (DOY 185-204, 14 of 20 days >32°C)
    if lag_year is not None:
        fig.add_vrect(
            x0=185, x1=204,
            fillcolor=NE_DROUGHT, opacity=0.10, line_width=0, layer="below",
        )
        fig.add_annotation(
            x=82, y=0.66,
            text="2022 mid-season heat<br>14 of 20 days >32°C",
            showarrow=False, xanchor="left", yanchor="middle",
            font=dict(size=10, color=NE_DROUGHT),
            align="left",
        )
        fig.add_vline(
            x=193, line_dash="dash", line_color=NE_DROUGHT, line_width=1, opacity=0.6,
        )
        fig.add_annotation(
            x=193, y=0.03, text="Jul 12 overpass",
            showarrow=False, xanchor="center", yanchor="bottom",
            font=dict(size=9, color="#55544e"),
        )

    _trends_layout(fig, 230)
    fig.update_layout(
        showlegend=True,
        legend=dict(orientation="h", y=1.12, x=0, font=dict(size=10)),
    )
    fig.update_xaxes(title="Day of year", range=[60, 335], tickfont=dict(size=10))
    fig.update_yaxes(
        title="NDVI (scene p95)", range=[0, 1], tickformat=".2f", nticks=5
    )
    fig.add_hline(y=0.91, line_dash="dot", line_color="#8a8f6a", line_width=1)
    fig.add_annotation(
        x=330, y=0.955, text="peak ≈ 0.91 every season",
        showarrow=False, xanchor="right",
        font=dict(size=10, color="#4f6b2a"),
    )
    return fig


def fig_ne_crop_lag(farm_story: dict) -> Optional[go.Figure]:
    """
    Nebraska: 2022 field-level timing divergence (not farm-wide heat stress).

    Shows that the mid-July lag was field-specific: two soybean fields (ne-r8, ne-r9)
    lagged while one soybean field (ne-r2) stayed on pace and corn averaged 0.890.
    Heat was farm-wide (14 of 20 days >32°C), so field-level differences (planting date,
    irrigation, variety, or soil timing) likely drove the divergence. All fields
    recovered to full canopy by peak.
    """
    if not farm_story or farm_story.get("story_type") != "ne_canopy_stability":
        return None
    corn = farm_story.get("corn_line_lag_year") or []
    soy = farm_story.get("soy_lines_lag_year") or {}
    lag_year = farm_story.get("lag_year")
    if len(corn) < 2 or not soy:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[p["doy"] for p in corn],
            y=[p["ndvi"] for p in corn],
            mode="lines+markers",
            name="Corn (mean)",
            line=dict(color=NE_CORN, width=3.2),
            marker=dict(size=6, color=NE_CORN),
            hovertemplate="Corn · DOY %{x}<br>NDVI %{y:.3f}<extra></extra>",
        )
    )
    for index, (field_id, points) in enumerate(sorted(soy.items())):
        points = sorted(points, key=lambda p: p["doy"])
        if len(points) < 2:
            continue
        color = NE_SOY_COLORS[index % len(NE_SOY_COLORS)]
        fig.add_trace(
            go.Scatter(
                x=[p["doy"] for p in points],
                y=[p["ndvi"] for p in points],
                mode="lines+markers",
                name=f"{field_id} (soy)",
                line=dict(color=color, width=1.8, dash="dot"),
                marker=dict(size=5, color=color),
                hovertemplate=(
                    f"{field_id} · DOY %{{x}}<br>NDVI %{{y:.3f}}<extra></extra>"
                ),
            )
        )

    _trends_layout(fig, 230)
    fig.update_layout(
        showlegend=True,
        legend=dict(orientation="h", y=1.12, x=0, font=dict(size=10)),
        title="2022: field-specific timing divergence (heat was farm-wide; lag was not)"
    )
    fig.update_xaxes(title="Day of year", range=[150, 300], tickfont=dict(size=10))
    fig.update_yaxes(
        title="NDVI (scene p95)", range=[0, 1], tickformat=".2f", nticks=5
    )
    n_lagging = len(farm_story.get("lagging_soy_fields") or [])
    n_soy = len(farm_story.get("soy_fields_lag_year") or []) or len(soy)
    fig.add_annotation(
        x=220, y=0.30,
        text=f"2022: field-specific, not farm-wide. {n_lagging} of {n_soy} soybean fields lagged mid-July, then recovered.",
        showarrow=False, font=dict(size=10, color="#8a3b2e"),
    )
    return fig
