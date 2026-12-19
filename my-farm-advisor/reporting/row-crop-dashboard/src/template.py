"""
HTML template: render a fully self-contained, offline dashboard.

All assets are inlined (Plotly.js, CSS). Figures carry their GeoJSON inline.
No external network requests are made at view time.
"""

import json
import logging
import math
from html import escape as html_escape
from typing import Optional

import pandas as pd

from texture import TEXTURE_CLASS_COLORS, classify as classify_texture
from constraints import STATUS_LABEL, constraint_threshold_rows
from data_loader import poor_share_strict

try:  # Plotly ships the full JS bundle; inline it for true offline viewing.
    from plotly.offline import get_plotlyjs
except Exception:  # pragma: no cover - plotting still degrades gracefully
    get_plotlyjs = None

logger = logging.getLogger(__name__)


def _plotly_js() -> str:
    """Return the Plotly.js bundle to inline, or an empty string."""
    if get_plotlyjs is None:
        return ""
    try:
        return get_plotlyjs()
    except Exception:  # pragma: no cover
        return ""


def _fnum(value, digits: int = 2):
    """Round a numeric value for JSON, returning None for missing values."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return round(number, digits)


def _ftext(value) -> str:
    """Return a clean string for a possibly-missing pandas value."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def _as_int(value, default: int = 0) -> int:
    """Best-effort integer conversion for possibly-missing values."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number) or math.isinf(number):
        return default
    return int(number)


SURFACE_DEPTH_CM = 30
PROFILE_DEPTH_CM = 200


def _numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _window_thickness(sub: pd.DataFrame, bottom_cm: int) -> pd.Series:
    """Thickness of each horizon inside 0..bottom_cm, in cm."""
    top = _numeric(sub["top_cm"]).fillna(0.0).clip(lower=0.0, upper=bottom_cm)
    bottom = _numeric(sub["bottom_cm"]).fillna(0.0).clip(lower=0.0, upper=bottom_cm)
    return (bottom - top).clip(lower=0.0)


def _surface_weighted(sub: pd.DataFrame, name: str) -> Optional[float]:
    """Thickness × component-share weighted mean over the top 30 cm."""
    thickness = _window_thickness(sub, SURFACE_DEPTH_CM)
    component_pct = _numeric(sub["component_pct"])
    weights = thickness * component_pct
    values = _numeric(sub[name])
    mask = values.notna() & weights.notna() & (weights > 0)
    if mask.any():
        return float((values[mask] * weights[mask]).sum() / weights[mask].sum())
    fallback = values.dropna()
    return float(fallback.mean()) if not fallback.empty else None


def _surface_om_ph(sub: pd.DataFrame):
    """OM and pH over 0-30 cm, matching the ingest summary method exactly."""
    thickness = _window_thickness(sub, SURFACE_DEPTH_CM)
    component_pct = _numeric(sub["component_pct"])
    weights = thickness * component_pct
    om = _numeric(sub["om"])
    ph = _numeric(sub["ph"])
    mask = (
        om.notna() & ph.notna() & weights.notna() & (weights > 0)
    )
    if mask.any():
        total = weights[mask].sum()
        return (
            float((om[mask] * weights[mask]).sum() / total),
            float((ph[mask] * weights[mask]).sum() / total),
        )
    return (
        float(om.dropna().mean()) if om.notna().any() else None,
        float(ph.dropna().mean()) if ph.notna().any() else None,
    )


def _profile_available_water_cm(sub: pd.DataFrame) -> Optional[float]:
    """Plant-available water storage to 200 cm, in cm (SSURGO AWC × depth)."""
    awc = _numeric(sub["awc"])
    component_pct = _numeric(sub["component_pct"])
    thickness = _numeric(sub["bottom_cm"]) - _numeric(sub["top_cm"])
    mask = (
        awc.notna() & component_pct.notna() & thickness.notna() & (thickness > 0)
    )
    if not mask.any():
        return None
    depth_weight = thickness[mask] * component_pct[mask]
    total = depth_weight.sum()
    if total <= 0:
        return None
    return float((awc[mask] * depth_weight).sum() / total * PROFILE_DEPTH_CM)


def _profile_mean(sub: pd.DataFrame, name: str) -> Optional[float]:
    values = _numeric(sub[name]).dropna()
    return float(values.mean()) if not values.empty else None


def _weighted_summary(
    sub: pd.DataFrame, restriction_count: int = 0, soil_row: Optional[dict] = None
):
    """Summary using the same depth bases as the SSURGO constraint table.

    OM, pH, and texture use the 0-30 cm surface layer, weighted by horizon
    thickness and component share. AWC is total plant-available water to
    200 cm, in cm. CEC keeps the constraint table's full-profile mean basis.
    When the ingest summary row is available, its OM/pH/AWC/CEC values are
    used directly so the detail card and the constraint table cannot drift.
    """
    if sub is None or sub.empty:
        return None

    om_calc, ph_calc = _surface_om_ph(sub)
    clay = _fnum(_surface_weighted(sub, "clay"), 1)
    silt = _fnum(_surface_weighted(sub, "silt"), 1)
    sand = _fnum(_surface_weighted(sub, "sand"), 1)
    texture = "Unknown"
    if clay is not None and silt is not None and sand is not None:
        texture = classify_texture(clay, silt, sand)

    row = soil_row or {}
    om = _fnum(row.get("avg_om_pct"), 1)
    if om is None:
        om = _fnum(om_calc, 1)
    ph = _fnum(row.get("avg_ph"), 2)
    if ph is None:
        ph = _fnum(ph_calc, 2)
    awc = _fnum(row.get("total_aws_cm"), 1)
    if awc is None:
        awc = _fnum(_profile_available_water_cm(sub), 1)
    cec = _fnum(row.get("avg_cec"), 1)
    if cec is None:
        cec = _fnum(_profile_mean(sub, "cec"), 1)

    drainage_values = sub["drainage"].dropna()
    drainage = (
        _ftext(drainage_values.mode().iloc[0])
        if not drainage_values.empty
        else ""
    )

    component_weights = (
        sub.groupby("component")["thickness_cm"].sum().sort_values(ascending=False)
    )
    dominant = _ftext(component_weights.index[0]) if not component_weights.empty else ""

    return {
        "texture": texture,
        "drainage": drainage,
        "dominant": dominant,
        "clay": clay,
        "silt": silt,
        "sand": sand,
        "om": om,
        "ph": ph,
        "awc": awc,
        "cec": cec,
        "bd": _fnum(_surface_weighted(sub, "bulk_density"), 2),
        "components": int(sub["component"].nunique()),
        "map_units": int(sub["map_unit"].nunique()),
        "restrictions": int(restriction_count),
    }


def _summary_from_soil_row(row: dict, restriction_count: int = 0):
    """Fallback summary built from the farm-level SSURGO summary table."""
    if not row:
        return None
    clay = _fnum(row.get("avg_clay_pct"), 1)
    sand = _fnum(row.get("avg_sand_pct"), 1)
    silt = None
    if clay is not None and sand is not None:
        silt = _fnum(max(0.0, 100.0 - clay - sand), 1)
    texture = (
        classify_texture(clay, silt, sand)
        if clay is not None and silt is not None
        else "Unknown"
    )
    return {
        "texture": texture,
        "drainage": _ftext(row.get("drainage_class")),
        "dominant": _ftext(row.get("dominant_soil")),
        "clay": clay,
        "silt": silt,
        "sand": sand,
        "om": _fnum(row.get("avg_om_pct"), 1),
        "ph": _fnum(row.get("avg_ph"), 2),
        "awc": _fnum(row.get("total_aws_cm"), 1),
        "cec": _fnum(row.get("avg_cec"), 1),
        "bd": None,
        "components": _as_int(row.get("n_components")),
        "map_units": _as_int(row.get("n_mukeys")),
        "restrictions": int(restriction_count),
    }


def _apply_drainage_profile(summary: Optional[dict], profile: Optional[dict]) -> Optional[dict]:
    """Overlay area-weighted drainage and dominant-soil values on a summary."""
    if not summary or not profile:
        return summary

    dominant = _ftext(profile.get("dominant"))
    summary["drainage_dominant_share"] = _fnum(profile.get("dominant_share"), 1)
    if dominant:
        summary["drainage"] = dominant

    mix = profile.get("mix") or []
    if mix:
        summary["drainage_mix"] = [
            {"class": _ftext(item.get("class")), "pct": _fnum(item.get("pct"), 1)}
            for item in mix
            if _ftext(item.get("class"))
        ]
        # Strict wet share: poorly + very poorly only, matching the field brief.
        summary["drainage_poor_share"] = poor_share_strict(profile)
    summary["drainage_index"] = _fnum(profile.get("index"), 3)

    dominant_soil = _ftext(profile.get("dominant_soil"))
    if dominant_soil:
        summary["dominant"] = dominant_soil
    return summary


def _build_soil_detail(
    ctx,
    soil_horizons: Optional[pd.DataFrame],
    soil_restrictions: Optional[pd.DataFrame],
    soil_types: Optional[dict],
    soil_summary: Optional[dict],
    drainage_profiles: Optional[dict] = None,
    basemap: Optional[dict] = None,
) -> dict:
    """Assemble the JSON payload consumed by the SSURGO detail card."""
    field_ids = [field["field_id"] for field in ctx.fields]
    horizons_by_field = {}
    restrictions_by_field = {}

    if soil_restrictions is not None and not soil_restrictions.empty:
        for field_id, sub in soil_restrictions.groupby("field_id"):
            records = []
            for _, row in sub.iterrows():
                records.append(
                    {
                        "field_id": _ftext(field_id),
                        "component": _ftext(row.get("component")),
                        "kind": _ftext(row.get("kind")),
                        "top_cm": _fnum(row.get("top_cm"), 1),
                        "bottom_cm": _fnum(row.get("bottom_cm"), 1),
                        "hardness": _ftext(row.get("hardness")),
                    }
                )
            restrictions_by_field[_ftext(field_id)] = records

    if soil_horizons is not None and not soil_horizons.empty:
        for field_id, sub in soil_horizons.groupby("field_id"):
            records = []
            for _, row in sub.iterrows():
                records.append(
                    {
                        "field_id": _ftext(field_id),
                        "component": _ftext(row.get("component")),
                        "map_unit": _ftext(row.get("map_unit")),
                        "component_pct": _fnum(row.get("component_pct"), 0),
                        "drainage": _ftext(row.get("drainage")),
                        "top_cm": _fnum(row.get("top_cm"), 1),
                        "bottom_cm": _fnum(row.get("bottom_cm"), 1),
                        "thickness_cm": _fnum(row.get("thickness_cm"), 1),
                        "texture": _ftext(row.get("texture_class")),
                        "clay": _fnum(row.get("clay"), 1),
                        "silt": _fnum(row.get("silt"), 1),
                        "sand": _fnum(row.get("sand"), 1),
                        "om": _fnum(row.get("om"), 2),
                        "ph": _fnum(row.get("ph"), 2),
                        "awc": _fnum(row.get("awc"), 3),
                        "cec": _fnum(row.get("cec"), 1),
                        "bd": _fnum(row.get("bulk_density"), 2),
                    }
                )
            horizons_by_field[_ftext(field_id)] = records

    profiles = drainage_profiles or {}
    summaries = {}
    for field_id in field_ids:
        profile = profiles.get(str(field_id))
        if soil_horizons is not None and field_id in horizons_by_field:
            sub = soil_horizons[soil_horizons["field_id"] == field_id]
            count = len(restrictions_by_field.get(field_id, []))
            summary = _weighted_summary(
                sub, count, (soil_summary or {}).get(field_id)
            )
        else:
            fallback = (soil_summary or {}).get(field_id)
            summary = _summary_from_soil_row(
                fallback, len(restrictions_by_field.get(field_id, []))
            )
        summaries[field_id] = _apply_drainage_profile(summary, profile)

    farm_summary = None
    if soil_horizons is not None and not soil_horizons.empty:
        farm_summary = _weighted_summary(
            soil_horizons, sum(len(v) for v in restrictions_by_field.values())
        )
    if farm_summary is None:
        rows = [s for s in summaries.values() if s]
        if rows:
            farm_summary = {
                key: (
                    round(sum(r[key] for r in rows if r.get(key) is not None) /
                          max(1, sum(1 for r in rows if r.get(key) is not None)), 1)
                    if key in {"clay", "silt", "sand", "om", "ph", "awc", "cec"}
                    else None
                )
                for key in ("clay", "silt", "sand", "om", "ph", "awc", "cec")
            }
            farm_summary.update(
                {
                    "texture": "Mixed",
                    "drainage": "",
                    "dominant": "",
                    "bd": None,
                    "components": len(field_ids),
                    "map_units": sum((s or {}).get("map_units", 0) for s in rows),
                    "restrictions": sum(len(v) for v in restrictions_by_field.values()),
                }
            )
    summaries["__all__"] = _apply_drainage_profile(
        farm_summary, profiles.get("__all__")
    )

    types_payload = {}
    for field_id, collection in (soil_types or {}).items():
        features = []
        for feature in collection.get("features", []):
            properties = dict(feature.get("properties") or {})
            properties["field_id"] = field_id
            features.append(
                {
                    "type": "Feature",
                    "geometry": feature.get("geometry"),
                    "properties": properties,
                }
            )
        types_payload[field_id] = {"type": "FeatureCollection", "features": features}

    return {
        "order": field_ids,
        "summaries": summaries,
        "horizons": horizons_by_field,
        "restrictions": restrictions_by_field,
        "soil_types": types_payload,
        "basemap": basemap,
    }



def _status_chip(status: str) -> str:
    """Colored rating chip for the constraint tables."""
    key = status if status in STATUS_LABEL else "unknown"
    label = STATUS_LABEL.get(key, "No data")
    return f'<span class="constraint-chip constraint-{key}">{label}</span>'


def _build_constraint_table_html(constraints: Optional[pd.DataFrame]) -> str:
    """Per-field primary limiting factor and constraint counts."""
    if constraints is None or constraints.empty:
        return '<p class="figure-fallback">No SSURGO constraint data available.</p>'

    ordered = constraints.sort_values("sampling_priority")
    rows = []
    for _, row in ordered.iterrows():
        field_id = _ftext(row.get("field_id"))
        primary = _ftext(row.get("primary_factor")) or "No data"
        value = _ftext(row.get("primary_value")) or "-"
        status = _ftext(row.get("primary_status")) or "unknown"
        rows.append(
            "<tr>"
            f"<td><strong>{field_id}</strong></td>"
            f"<td>{primary}</td>"
            f"<td>{value}</td>"
            f"<td>{_status_chip(status)}</td>"
            f"<td>{_as_int(row.get('constraint_count'))}</td>"
            f"<td>{_as_int(row.get('watch_count'))}</td>"
            f"<td>{_as_int(row.get('sampling_priority'))}</td>"
            "</tr>"
        )

    return (
        '<div class="soil-table-wrap">'
        '<table class="score-table constraint-table">'
        "<thead><tr>"
        "<th>Field</th><th>Primary limiting factor</th><th>Value</th>"
        "<th>Rating</th><th>Constraints</th><th>Watch</th><th>Sample priority</th>"
        "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _build_threshold_table_html() -> str:
    """Reference table of the documented indicator thresholds."""
    rows = []
    for item in constraint_threshold_rows():
        rows.append(
            "<tr>"
            f"<td>{item['Indicator']}</td>"
            f"<td>{item['Adequate']}</td>"
            f"<td>{item['Watch']}</td>"
            f"<td>{item['Constraint']}</td>"
            "</tr>"
        )
    return (
        '<table class="threshold-table">'
        "<thead><tr><th>Indicator</th><th>Adequate</th><th>Watch</th><th>Constraint</th></tr></thead>"
        "<tbody>" + "".join(rows) + "</tbody></table>"
    )


def render_html(
    ctx,
    figures: dict,
    soil_health_scores: Optional[pd.DataFrame],
    risk_scores: Optional[pd.DataFrame],
    narrative: dict,
    soil_horizons: Optional[pd.DataFrame] = None,
    soil_restrictions: Optional[pd.DataFrame] = None,
    soil_types: Optional[dict] = None,
    soil_summary: Optional[dict] = None,
    drainage_profiles: Optional[dict] = None,
    soil_constraints: Optional[pd.DataFrame] = None,
    field_brief: Optional[dict] = None,
    brief_style: str = "trends",
) -> str:
    """
    Render self-contained HTML dashboard.

    Args:
        ctx: GrowerContext
        figures: dict of Plotly Figure objects keyed by name:
            'ndvi', 'climate', 'field_map', 'soil', 'texture', 'constraints'
        soil_health_scores: DataFrame of scores + components
        risk_scores: DataFrame of scores + components
        narrative: dict with interpretation blocks
        soil_horizons: optional DataFrame of SSURGO horizon records
        soil_restrictions: optional DataFrame of restrictive features
        soil_types: optional dict of per-field soil-type GeoJSON
        soil_summary: optional dict of farm-level SSURGO summaries
        drainage_profiles: optional area-weighted drainage composition per field
        soil_constraints: optional transparent SSURGO constraint profile
        field_brief: optional grower brief; when set, the brief leads the page
            and the existing sections follow on the same page
        brief_style: "trends" (default, Trends + KPIs) or "brief" (previous
            brief variant)

    Returns:
        HTML string (self-contained, offline)
    """
    # Embed figures as real JSON objects (not repr strings) so JS can consume them.
    figures_payload = {}
    for name, fig in figures.items():
        if fig is not None:
            try:
                figures_payload[name] = json.loads(fig.to_json())
            except Exception:
                figures_payload[name] = None
        else:
            figures_payload[name] = None

    # Escape "</" so a stray sequence cannot terminate the <script> block.
    figures_js = json.dumps(figures_payload).replace("</", "<\\/")
    plotly_js = _plotly_js()

    # Human-readable labels sourced from metadata (no hardcoded grower/region).
    grower_label = (
        ctx.farm_metadata.get("display_name")
        or ctx.grower_slug.replace("-", " ").title()
    )
    region_label = (
        ctx.farm_metadata.get("region")
        or ctx.farm_metadata.get("state")
        or "Unknown Region"
    )

    # Prepare score tables
    soil_table_html = (
        _dataframe_to_html(soil_health_scores, "SSURGO Suitability")
        if soil_health_scores is not None
        else "<p>No soil data available</p>"
    )
    risk_table_html = _build_risk_table_html(risk_scores)

    # Transparent constraint profile content.
    constraint_table_html = _build_constraint_table_html(soil_constraints)
    threshold_table_html = _build_threshold_table_html()

    # Build narrative sections
    narrative_html = _build_narrative_html(narrative)

    # Fetch a satellite backdrop once at build time and embed it as a data URI
    # so both maps keep a real map background while staying offline at view time.
    basemap = None
    try:
        from basemap import build_basemap, bounds_from_geojson

        field_geojson = soil_types
        if not field_geojson:
            field_map = figures_payload.get("field_map") or {}
            maps = field_map.get("data") or []
            if maps:
                field_geojson = maps[0].get("geojson")
        basemap = build_basemap(bounds_from_geojson(field_geojson))
    except Exception as exc:  # pragma: no cover - backdrop is optional
        logger.warning("Could not build map basemap: %s", exc)
        basemap = None

    # Layer choices for the combined field/soil map dropdown (populated
    # server-side so the options are present even before the script runs).
    # Field-metric layers come from the Plotly updatemenu; the soil-attribute
    # layers mirror the former soil-type map dropdown.
    field_map_layer_options = ""
    fm_payload = figures_payload.get("field_map") or {}
    fm_menus = ((fm_payload.get("layout") or {}).get("updatemenus") or [])
    fm_buttons = (fm_menus[0].get("buttons") or []) if fm_menus else []
    if fm_buttons:
        field_map_layer_options += '<optgroup label="Field metrics">'
        for index, button in enumerate(fm_buttons):
            label = button.get("label") or "Layer"
            field_map_layer_options += (
                f'<option value="field:{index}">{html_escape(str(label))}</option>'
            )
        field_map_layer_options += "</optgroup>"
    soil_layer_choices = [
        ("series", "Soil series"),
        ("texture", "Texture class"),
        ("drainage", "Drainage class"),
        ("clay", "Clay %"),
        ("silt", "Silt %"),
        ("sand", "Sand %"),
        ("om", "Organic matter %"),
        ("ph", "pH"),
        ("awc", "AWC"),
        ("cec", "CEC"),
    ]
    field_map_layer_options += '<optgroup label="Soil attributes">'
    for metric, label in soil_layer_choices:
        field_map_layer_options += (
            f'<option value="soil:{metric}">{html_escape(label)}</option>'
        )
    field_map_layer_options += "</optgroup>"

    # Soil texture and SSURGO detail payloads (JSON for the client renderers).
    soil_detail = _build_soil_detail(
        ctx, soil_horizons, soil_restrictions, soil_types, soil_summary,
        drainage_profiles, basemap=basemap,
    )
    soil_detail_js = json.dumps(soil_detail, separators=(",", ":")).replace("</", "<\\/")

    extra_css = """
        /* ----- Soil texture triangle + SSURGO detail ----- */
        .card-head-flex {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.75rem;
            flex-wrap: wrap;
        }
        .card-head-flex h3 { margin: 0; }
        #fig-map {
            min-height: 0;
        }
        #fig-map svg {
            display: block;
            width: 100%;
            height: auto;
            border-radius: 6px;
            background: #eef0ea;
        }
        #fig-map path { transition: fill-opacity 0.15s; }
        #fig-map path:hover { fill-opacity: 1; }
        #fig-map path[data-field] { cursor: pointer; }
        #fig-map path.selected {
            stroke: #17324d;
            stroke-width: 2.6;
            fill-opacity: 1;
        }
        #fig-map-legend:empty { display: none; }
        .field-detail-card .figure-card-header { padding: 0.85rem 1rem; }
        .field-detail-card .figure-card-header h3 { font-size: 1.05rem; }
        .field-detail-card .soil-control {
            gap: 0.3rem;
            font-size: 0.78rem;
        }
        .field-detail-card .soil-control select {
            max-width: 220px;
            padding: 0.22rem 0.35rem;
            font-size: 0.78rem;
        }
        .field-detail-card .btn-sm {
            padding: 0.28rem 0.45rem;
            font-size: 0.76rem;
        }
        .field-detail-card .btn-download:disabled {
            opacity: 0.55;
            cursor: not-allowed;
        }
        .field-detail-card .figure-card-body { padding: 1rem 1.1rem; }
        .field-detail-card .soil-summary {
            grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
            gap: 0.55rem;
            margin-bottom: 0.9rem;
        }
        .field-detail-card .soil-panel {
            padding: 0.75rem;
            margin-bottom: 0.75rem;
        }
        .field-detail-card .soil-panel h4 {
            font-size: 0.9rem;
            margin-bottom: 0.45rem;
        }
        .field-detail-card .soil-panel-head h4 { margin: 0; }
        .field-detail-card .soil-table-wrap { max-height: 320px; }
        .field-detail-card .soil-restriction-table { font-size: 0.82rem; }
        .field-detail-card .soil-column { width: 106px; flex: 0 0 106px; }
        .field-detail-card .soil-depth-axis { width: 38px; flex: 0 0 38px; }
        .field-detail-empty {
            color: #6c757d;
            font-size: 0.88rem;
            line-height: 1.5;
            padding: 1rem 0.25rem;
        }
        .soil-control {
            display: flex;
            align-items: center;
            gap: 0.45rem;
            font-size: 0.85rem;
            color: #fff;
        }
        .soil-control select {
            padding: 0.3rem 0.5rem;
            border-radius: 4px;
            border: 1px solid rgba(255,255,255,0.55);
            background: #fff;
            color: #111;
            font-size: 0.85rem;
        }
        .btn-download {
            background: #fff;
            color: #1e3a5f;
            border: 1px solid #fff;
            font-weight: 600;
        }
        .btn-download:hover { background: #eef3fa; }
        .soil-summary {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(126px, 1fr));
            gap: 0.55rem;
            margin-bottom: 1.25rem;
        }
        .soil-stat {
            background: var(--light-bg);
            border-left: 3px solid var(--secondary-color);
            border-radius: 4px;
            padding: 0.5rem 0.65rem;
        }
        .soil-stat .label {
            font-size: 0.68rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #6c757d;
        }
        .soil-stat .value {
            font-size: 1rem;
            font-weight: 600;
            color: #1e3a5f;
            word-break: break-word;
        }
        .soil-drainage-mix {
            grid-column: 1 / -1;
            background: var(--light-bg);
            border-left: 3px solid var(--secondary-color);
            border-radius: 4px;
            padding: 0.5rem 0.65rem;
        }
        .soil-basis-note {
            grid-column: 1 / -1;
            font-size: 0.72rem;
            line-height: 1.45;
            color: #6c757d;
            padding: 0.15rem 0.1rem 0;
        }
        .soil-drainage-mix-title {
            font-size: 0.68rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #6c757d;
            margin-bottom: 0.3rem;
        }
        .soil-drainage-chips {
            display: flex;
            flex-wrap: wrap;
            gap: 0.3rem 0.8rem;
            font-size: 0.8rem;
            color: #333;
        }
        .soil-drainage-chip {
            display: inline-flex;
            align-items: center;
            gap: 0.32rem;
        }
        .soil-drainage-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            display: inline-block;
            border: 1px solid rgba(0,0,0,0.18);
        }
        .soil-panel {
            background: #fff;
            border: 1px solid #e6e6e6;
            border-radius: 6px;
            padding: 0.85rem;
        }
        .soil-panel h4 {
            margin: 0 0 0.55rem;
            font-size: 0.98rem;
            color: var(--primary-color);
        }
        .soil-panel-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 0.5rem;
            flex-wrap: wrap;
            margin-bottom: 0.45rem;
        }
        .soil-panel-head h4 { margin: 0; }
        .soil-panel-head select {
            padding: 0.24rem 0.4rem;
            border: 1px solid #ccc;
            border-radius: 4px;
            font-size: 0.82rem;
            background: #fff;
        }
        .soil-row { margin-bottom: 1.25rem; }
        .soil-map { width: 100%; min-height: 300px; }
        .soil-map svg { display: block; width: 100%; height: auto; }
        .soil-map path:hover { stroke: #111; stroke-width: 1.4; cursor: pointer; }
        .soil-map-legend {
            display: flex;
            flex-wrap: wrap;
            gap: 0.35rem 0.85rem;
            margin-top: 0.55rem;
            font-size: 0.74rem;
            color: #444;
            line-height: 1.35;
        }
        .soil-legend-item {
            display: inline-flex;
            align-items: center;
            gap: 0.32rem;
        }
        .soil-swatch {
            width: 12px;
            height: 12px;
            border-radius: 2px;
            display: inline-block;
            border: 1px solid rgba(0,0,0,0.18);
        }
        .soil-gradient {
            height: 12px;
            width: 120px;
            border-radius: 2px;
            border: 1px solid rgba(0,0,0,0.18);
            display: inline-block;
        }
        .soil-empty {
            color: #888;
            font-size: 0.88rem;
            padding: 0.8rem 0;
        }
        .soil-profile {
            display: flex;
            gap: 0.6rem;
            align-items: flex-start;
            min-height: 320px;
            overflow-x: auto;
            padding-bottom: 0.25rem;
        }
        .soil-depth-axis {
            position: relative;
            width: 40px;
            height: 320px;
            flex: 0 0 40px;
            font-size: 0.66rem;
            color: #666;
            margin-top: 2.5rem;
        }
        .soil-depth-tick {
            position: absolute;
            right: 4px;
            transform: translateY(-50%);
        }
        .soil-pit {
            display: flex;
            gap: 0.5rem;
            align-items: flex-start;
        }
        .soil-column { width: 112px; flex: 0 0 112px; }
        .soil-column-title {
            font-size: 0.72rem;
            font-weight: 600;
            color: #1e3a5f;
            height: 2.5rem;
            line-height: 1.15;
        }
        .soil-column-title small {
            display: block;
            font-weight: 400;
            color: #777;
            font-size: 0.64rem;
        }
        .soil-column-body {
            position: relative;
            height: 320px;
            border: 1px solid #999;
            background: #fafafa;
            display: flex;
            flex-direction: column;
        }
        .soil-hz {
            width: 100%;
            border-bottom: 1px solid rgba(255,255,255,0.7);
            font-size: 0.6rem;
            color: #fff;
            display: flex;
            align-items: center;
            justify-content: center;
            text-align: center;
            padding: 0 2px;
            text-shadow: 0 0 2px rgba(0,0,0,0.65);
            flex-shrink: 0;
        }
        .soil-table-wrap {
            max-height: 360px;
            overflow: auto;
            border: 1px solid #e6e6e6;
            border-radius: 4px;
        }
        .soil-table-wrap .score-table th {
            position: sticky;
            top: 0;
            background: #f1f4f8;
            z-index: 1;
        }
        .soil-restriction-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }
        .soil-restriction-table th,
        .soil-restriction-table td {
            padding: 0.35rem 0.5rem;
            border-bottom: 1px solid #e8e8e8;
            text-align: left;
        }
        @media (max-width: 575px) {
            .soil-column { width: 96px; flex-basis: 96px; }
            .soil-depth-axis { height: 280px; }
            .soil-column-body { height: 280px; }
        }

        /* ----- Field brief ----- */
        .brief {
            --brief-ink: #141413;
            --brief-ink-2: #3d3d3a;
            --brief-ink-3: #73726c;
            --brief-border: rgba(31,30,29,0.15);
            --brief-tile: #f5f4ed;
            font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
            color: var(--brief-ink);
            max-width: 900px;
            margin: 1.5rem auto 2rem;
        }
        .brief p { margin: 0; }
        .brief-top {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 8px;
        }
        .brief-title { font-size: 20px; font-weight: 600; }
        .brief-subtitle { font-size: 13px; color: var(--brief-ink-2); }
        .brief-pill {
            display: inline-flex;
            align-items: center;
            gap: 4px;
            font-size: 12px;
            font-weight: 500;
            padding: 2px 8px;
            border-radius: 8px;
            white-space: nowrap;
        }
        .pill-warning, .pill-medium { background: #f6eedf; color: #5a4815; }
        .pill-high { background: #f7ecec; color: #7f2c28; }
        .pill-low { background: #f0efea; color: #3d3d3a; }
        .brief-card {
            background: #fff;
            border: 0.5px solid var(--brief-border);
            border-radius: 12px;
            padding: 1rem 1.25rem;
            margin-top: 12px;
        }
        .brief-label { font-size: 13px; color: var(--brief-ink-2); }
        .brief-headline {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 22px;
            line-height: 1.35;
            margin-top: 6px !important;
        }
        .brief-kpis {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 12px;
            margin-top: 12px;
        }
        .brief-kpi { background: var(--brief-tile); border-radius: 8px; padding: 1rem; }
        .kpi-value {
            font-size: 24px;
            font-weight: 500;
            margin-top: 4px !important;
            font-variant-numeric: tabular-nums;
        }
        .kpi-value.kpi-hero {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 44px;
            line-height: 1;
            margin-top: 6px !important;
        }
        .kpi-sub { font-size: 12px; color: var(--brief-ink-2); margin-top: 2px !important; }
        .brief-card-title { font-size: 15px; font-weight: 600; }
        .brief-card-sub { font-size: 13px; color: var(--brief-ink-2); margin: 2px 0 10px !important; }
        .brief-note { font-size: 12px; color: var(--brief-ink-3); margin-top: 6px !important; }
        .brief-legend {
            display: flex;
            gap: 16px;
            font-size: 12px;
            color: var(--brief-ink-2);
            margin-bottom: 6px;
        }
        .brief-legend span { display: flex; align-items: center; gap: 4px; }
        .brief-legend i { display: inline-block; width: 10px; height: 10px; }
        .brief-actions { margin-top: 6px; }
        .brief-action {
            display: flex;
            gap: 12px;
            align-items: flex-start;
            padding: 10px 0;
            border-top: 0.5px solid var(--brief-border);
        }
        .brief-action:first-child { border-top: 0; }
        .brief-action-icon { color: var(--brief-ink-3); padding-top: 1px; }
        .brief-action-body { flex: 1; }
        .brief-action-title { font-size: 14px; font-weight: 600; }
        .brief-action-why { font-size: 13px; color: var(--brief-ink-2); }
        .brief-sources { font-size: 12px; color: var(--brief-ink-3); margin-top: 10px !important; }
        /* ----- Grower brief: Trends + KPIs ----- */
        body.trends-page { background: #faf9f5; }
        body.trends-page .navbar { background: #3f5522; }
        .trends {
            --brief-ink: #141413;
            --brief-ink-2: #3d3d3a;
            --brief-ink-3: #73726c;
            --brief-border: rgba(31,30,29,0.15);
            color: var(--brief-ink);
            font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
            max-width: 900px;
            margin: 1.5rem auto 2rem;
        }
        .trends p { margin: 0; }
        .trends-top {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 8px;
        }
        .trends-title { font-size: 24px; font-weight: 700; letter-spacing: -0.01em; }
        .trends-subtitle { font-size: 13px; color: var(--brief-ink-2); }
        .trends-card {
            background: #fff;
            border: 0.5px solid var(--brief-border);
            border-radius: 14px;
            padding: 1.1rem 1.25rem;
            margin-top: 12px;
        }
        .trends-headline-card { background: #f5f4ed; }
        .trends-eyebrow {
            font-size: 12px;
            font-weight: 600;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: var(--brief-ink-3);
        }
        .trends-headline {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 22px;
            line-height: 1.35;
            margin-top: 6px !important;
            margin-bottom: 0.55rem !important;
        }
        .trends-subhead {
            font-size: 15px;
            line-height: 1.4;
            color: var(--brief-ink-2);
            margin-top: 8px !important;
            max-width: 62ch;
        }
        .trends-card-title { font-size: 17px; font-weight: 600; margin-bottom: 8px !important; }
        .trends-grid {
            display: grid;
            grid-template-columns: 1.35fr 1fr;
            gap: 14px;
            align-items: stretch;
        }
        .trends-chart-title { font-size: 12px; font-weight: 600; color: var(--brief-ink-2); }
        .trends-chart-note {
            font-size: 10.5px;
            color: var(--brief-ink-3);
            margin-top: 4px !important;
            line-height: 1.35;
        }
        .trends-tiles { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
        .trend-tile {
            position: relative;
            background: #f5f4ed;
            border-radius: 10px;
            padding: 0.7rem 0.75rem;
        }
        .trend-icon { position: absolute; top: 8px; right: 8px; color: #6b7f3a; }
        .trend-value {
            font-size: 23px;
            font-weight: 600;
            line-height: 1.1;
            font-variant-numeric: tabular-nums;
            white-space: nowrap;
            margin-top: 2px !important;
            /* Reserve the top-right corner so the value wraps before the icon. */
            padding-right: 22px;
        }
        .trend-value--text {
            font-size: 14px;
            line-height: 1.25;
            white-space: normal;
            overflow-wrap: anywhere;
        }
        .trend-label { font-size: 12px; font-weight: 500; margin-top: 2px !important; }
        .trend-sub { font-size: 11px; color: var(--brief-ink-3); margin-top: 2px !important; }
        .trends-bars {
            display: grid;
            grid-template-columns: 1fr 92px;
            gap: 10px;
            align-items: end;
            margin-top: 12px;
            border-top: 0.5px solid var(--brief-border);
            padding-top: 10px;
        }
        .trends-plant { padding-bottom: 6px; }
        .trends-plant svg { width: 100%; height: auto; display: block; }
        @media (max-width: 720px) {
            .trends-grid, .trends-bars { grid-template-columns: 1fr; }
            .trends-plant { display: none; }
        }
        @media print {
            .trends { margin-top: 0; }
            .trends-card, .trends-tiles { break-inside: avoid; box-shadow: none; }
            body.trends-page { background: #fff; }
        }

        .appendix-body {
            background: white;
            border-radius: 8px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            margin: 1rem 0 2rem;
            padding: 1.5rem 1.5rem 0.5rem;
        }
        .methods-list { margin: 0; padding-left: 1.2rem; line-height: 1.6; font-size: 0.92rem; }
        @media print {
            .brief { margin-top: 0; }
            .brief-card, .brief-kpis, .figure-card { break-inside: avoid; box-shadow: none; }
            .figure-card:hover { transform: none; }
            .appendix-body { box-shadow: none; }
        }

        /* ----- SSURGO soil constraints ----- */
        .constraint-chip {
            display: inline-block;
            padding: 0.12rem 0.5rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            white-space: nowrap;
        }
        .constraint-good { background: #e6f4ea; color: #1b5e20; }
        .constraint-watch { background: #fff4d6; color: #8a5a00; }
        .constraint-constraint { background: #fde7e7; color: #b71c1c; }
        .constraint-unknown { background: #eceff1; color: #546e7a; }
        .constraint-table td, .constraint-table th { white-space: nowrap; }
        .constraint-badge {
            display: inline-block;
            padding: 0.15rem 0.55rem;
            border-radius: 999px;
            background: #eceff1;
            color: #455a64;
            font-size: 0.74rem;
            font-weight: 600;
        }
        .threshold-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
        }
        .threshold-table th, .threshold-table td {
            padding: 0.3rem 0.45rem;
            border-bottom: 1px solid #e8e8e8;
            text-align: left;
        }
    """

    texture_card_html = """
        <div class="figure-card">
            <div class="figure-card-header">
                <div class="card-head-flex">
                    <h3>🔺 USDA Soil Texture Triangle</h3>
                    <div class="soil-control texture-controls">
                        <label for="texture-depth-select">Depth</label>
                        <select id="texture-depth-select"></select>
                        <label for="texture-field-select">Field</label>
                        <select id="texture-field-select"></select>
                        <label class="texture-toggle" for="texture-horizons">
                            <input type="checkbox" id="texture-horizons"> horizons
                        </label>
                        <button id="texture-fit" class="btn btn-sm btn-light" type="button">⤢ Fit</button>
                        <button id="texture-reset" class="btn btn-sm btn-light" type="button">↺ Reset</button>
                    </div>
                </div>
            </div>
            <div class="figure-card-body">
                <div id="fig-texture" class="figure-container" style="min-height:560px;"></div>
                <small class="text-muted">
                    Twelve USDA texture classes (clay at top, sand lower-left, silt lower-right).
                    The star is the thickness-weighted aggregate for the chosen depth window and
                    field; tick <em>horizons</em> to add distinct texture points inside that
                    window (marker size = total thickness). Depth is capped at the shallowest
                    restrictive layer. Hover for details, scroll or drag to zoom, double-click
                    to reset.
                </small>
                <div class="texture-band-legend">
                    <span><i style="background:#e8c9a0"></i>0–15 cm</span>
                    <span><i style="background:#c8956a"></i>15–60 cm</span>
                    <span><i style="background:#8b5a2b"></i>60+ cm</span>
                    <span>● size = total thickness of that texture</span>
                </div>
            </div>
        </div>
    """

    soil_card_html = """
        <div class="figure-card field-detail-card">
            <div class="figure-card-header">
                <div class="card-head-flex">
                    <h3>🔍 Field Details</h3>
                    <div class="soil-control">
                        <label for="soil-field-select">Field</label>
                        <select id="soil-field-select"></select>
                        <button id="soil-csv-btn" class="btn btn-sm btn-download" type="button">
                            ⬇️ CSV
                        </button>
                    </div>
                </div>
            </div>
            <div class="figure-card-body">
                <div id="field-detail-empty" class="field-detail-empty">
                    Click a field on the map (or choose a field from the dropdown) to see
                    its SSURGO soil summary, depth profile, horizon table, and restrictions.
                </div>
                <div id="field-detail-body" style="display:none;">
                    <div id="soil-summary" class="soil-summary"></div>

                    <div class="soil-panel">
                        <div class="soil-panel-head">
                            <h4>🕳️ Soil-pit depth profile</h4>
                            <select id="soil-attr" aria-label="Profile color attribute">
                                <option value="clay">Clay %</option>
                                <option value="silt">Silt %</option>
                                <option value="sand">Sand %</option>
                                <option value="om">Organic matter %</option>
                                <option value="ph">pH</option>
                                <option value="awc">AWC</option>
                                <option value="cec">CEC</option>
                            </select>
                        </div>
                        <div id="soil-profile" class="soil-profile"></div>
                        <div id="soil-profile-legend" class="soil-map-legend"></div>
                    </div>

                    <div class="soil-panel">
                        <h4>📋 Horizon detail</h4>
                        <div class="soil-table-wrap">
                            <table id="soil-horizon-table" class="score-table"></table>
                        </div>
                    </div>

                    <div class="soil-panel">
                        <h4>🚧 Restrictions</h4>
                        <div id="soil-restrictions"></div>
                    </div>

                    <small class="text-muted" style="display:block;margin-top:0.6rem;">
                        Source: USDA SSURGO map units, components, and horizons joined to field
                        boundaries. Drainage and dominant soil are area-weighted across the
                        field's map units and components, so a field can contain several
                        drainage classes. Depth values are centimetres (cm). Summary tiles use
                        the same depth basis as the constraint table: surface properties over
                        0–30 cm, AWC as total water to 200 cm, and CEC as a full-profile
                        horizon average.
                    </small>
                </div>
            </div>
        </div>
    """

    constraint_card_html = f"""
        <div class="figure-card">
            <div class="figure-card-header">
                <div class="card-head-flex">
                    <h3>🧭 SSURGO Soil Constraints</h3>
                    <span class="constraint-badge">Documented thresholds · no weighted composite</span>
                </div>
            </div>
            <div class="figure-card-body">
                <div id="fig-constraints" class="figure-container" style="min-height:420px;"></div>
                <small class="text-muted">
                    Each cell is rated against the documented thresholds below. Raw SSURGO
                    estimates are shown in the cell; hover for the threshold that applies.
                    A red cell is a constraint to investigate, not a weighted score. The
                    primary limiting factor is the worst-rated indicator; ties use a fixed
                    triage order (drainage, organic matter, available water, pH, erosion,
                    CEC, bulk density). Texture and bulk density are shown in the
                    Field Details panel below the field map.
                </small>
                <div class="row" style="margin-top:1rem;">
                    <div class="col-lg-7">
                        <h4>Primary limiting factor</h4>
                        {constraint_table_html}
                    </div>
                    <div class="col-lg-5">
                        <h4>Thresholds used</h4>
                        {threshold_table_html}
                    </div>
                </div>
                <div class="caveat-box">
                    <p>SSURGO values are survey estimates, not lab measurements. These
                    ratings prioritize scouting and sampling; they are not a validated
                    soil-health index.</p>
                </div>
            </div>
        </div>
    """

    soil_script = """
    <script>
        const soilDetail = __SOIL_DETAIL_JSON__;
        const textureColors = __TEXTURE_COLORS_JSON__;

        const EARTH_SERIES_COLORS = [
            '#6b4f3a', '#8a9a5b', '#b07d56', '#4f6457', '#c2a27a',
            '#7a8b8b', '#9c5b4a', '#a5a58d', '#5e503f', '#d4a373',
            '#6b705c', '#8f6b5a', '#87986a', '#a26769', '#7f5539',
            '#b7b7a4', '#4a6b5d', '#c9ada7', '#8c6d46', '#55707a'
        ];
        const DRAINAGE_ORDER = [
            'Excessively drained', 'Somewhat excessively drained',
            'Well drained', 'Moderately well drained',
            'Somewhat poorly drained', 'Poorly drained',
            'Very poorly drained'
        ];
        const DRAINAGE_RAMP = [
            '#d8c7a3', '#c3b083', '#a8a173', '#8c9370',
            '#71866f', '#5b7a74', '#48636c'
        ];
        const EARTH_RAMPS = {
            clay: ['#f4ece1', '#8a5a3b'],
            silt: ['#f6f0df', '#a98455'],
            sand: ['#f8efd8', '#b98a45'],
            om: ['#eef0e2', '#4b6b3a'],
            ph: ['#a0522d', '#f3eee3', '#4f6d7a'],
            awc: ['#edf1ee', '#3f6f78'],
            cec: ['#f3ece7', '#6d4c5a'],
            default: ['#f4ece1', '#6b4f3a']
        };
        const SOIL_METRICS = {
            clay: { label: 'Clay', unit: '%', digits: 1 },
            silt: { label: 'Silt', unit: '%', digits: 1 },
            sand: { label: 'Sand', unit: '%', digits: 1 },
            om: { label: 'Organic matter', unit: '%', digits: 2 },
            ph: { label: 'pH', unit: '', digits: 2 },
            awc: { label: 'AWC', unit: ' cm/cm', digits: 3 },
            cec: { label: 'CEC', unit: ' cmol(+)/kg', digits: 1 }
        };

        const fieldSelect = document.getElementById('soil-field-select');
        const attrSelect = document.getElementById('soil-attr');

        // Stable series colors across every field and every map render.
        const seriesIndex = {};
        let seriesCount = 0;
        Object.keys(soilDetail.soil_types).forEach(function(fid) {
            (soilDetail.soil_types[fid].features || []).forEach(function(feature) {
                const name = (feature.properties && feature.properties.compname) || 'Unknown';
                if (seriesIndex[name] === undefined) {
                    seriesIndex[name] = seriesCount;
                    seriesCount += 1;
                }
            });
        });

        function seriesColor(name) {
            const idx = seriesIndex[name] === undefined ? 0 : seriesIndex[name];
            return EARTH_SERIES_COLORS[idx % EARTH_SERIES_COLORS.length];
        }

        function fmt(value, digits, suffix) {
            if (value === null || value === undefined || value === '' || isNaN(value)) return '—';
            return Number(value).toFixed(digits === undefined ? 1 : digits) +
                (suffix === undefined ? '' : suffix);
        }

        function escapeHtml(value) {
            return String(value)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;');
        }

        function hexToRgb(hex) {
            const clean = hex.replace('#', '');
            return [
                parseInt(clean.substring(0, 2), 16),
                parseInt(clean.substring(2, 4), 16),
                parseInt(clean.substring(4, 6), 16)
            ];
        }

        function mixColor(low, high, fraction) {
            const a = hexToRgb(low);
            const b = hexToRgb(high);
            const t = Math.max(0, Math.min(1, fraction));
            const c = a.map(function(channel, i) {
                return Math.round(channel + (b[i] - channel) * t);
            });
            return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
        }

        function rampColor(stops, fraction) {
            const t = Math.max(0, Math.min(1, fraction));
            if (stops.length === 1) return stops[0];
            const scaled = t * (stops.length - 1);
            const index = Math.min(Math.floor(scaled), stops.length - 2);
            return mixColor(stops[index], stops[index + 1], scaled - index);
        }

        function rampGradient(stops) {
            return 'linear-gradient(90deg,' + stops.join(',') + ')';
        }

        function drainageFraction(name) {
            const index = DRAINAGE_ORDER.indexOf(name);
            if (index < 0) return 0.5;
            return index / (DRAINAGE_ORDER.length - 1);
        }

        function drainageColor(name) {
            return rampColor(DRAINAGE_RAMP, drainageFraction(name));
        }

        function brownRamp(t) {
            return mixColor('#f7f2e8', '#6b3d16', t);
        }

        function buildFieldSelect() {
            const options = [
                '<option value="">Select a field…</option>',
                '<option value="__all__">All fields (farm)</option>'
            ];
            soilDetail.order.forEach(function(fid) {
                options.push('<option value="' + escapeHtml(fid) + '">' + escapeHtml(fid) + '</option>');
            });
            fieldSelect.innerHTML = options.join('');
        }

        function renderSoilSummary(id) {
            const summary = soilDetail.summaries[id] || {};
            const dominantShare = summary.drainage_dominant_share == null
                ? '—'
                : fmt(summary.drainage_dominant_share, 0, '%') + ' of area';
            const wetShare = summary.drainage_poor_share == null
                ? '—'
                : fmt(summary.drainage_poor_share * 100, 0, '%') + ' of area';
            const stats = [
                ['Texture (0–30 cm)', summary.texture || '—'],
                ['Drainage class', summary.drainage || '—'],
                ['Dominant class', dominantShare],
                ['Poorly + very poorly', wetShare],
                ['Dominant soil', summary.dominant || '—'],
                ['Soil types', summary.components == null ? '—' : summary.components],
                ['Map units', summary.map_units == null ? '—' : summary.map_units],
                ['Clay (0–30 cm)', fmt(summary.clay, 1, '%')],
                ['Silt (0–30 cm)', fmt(summary.silt, 1, '%')],
                ['Sand (0–30 cm)', fmt(summary.sand, 1, '%')],
                ['Organic matter (0–30 cm)', fmt(summary.om, 1, '%')],
                ['pH (0–30 cm)', fmt(summary.ph, 2)],
                ['AWC (0–200 cm)', fmt(summary.awc, 0, ' cm')],
                ['CEC (full profile)', fmt(summary.cec, 1, ' cmol(+)/kg')],
                ['Restrictions', summary.restrictions == null ? 0 : summary.restrictions]
            ];
            let html = stats.map(function(pair) {
                return '<div class="soil-stat"><div class="label">' + pair[0] +
                    '</div><div class="value">' + pair[1] + '</div></div>';
            }).join('');

            html += '<div class="soil-basis-note">Organic matter, pH, and texture are ' +
                'thickness-weighted over the 0–30 cm surface layer to match the constraint ' +
                'table. AWC is total plant-available water to 200 cm. CEC is a full-profile ' +
                'horizon average, so its basis differs from the surface tiles.</div>';

            const mix = summary.drainage_mix || [];
            if (mix.length) {
                html += '<div class="soil-drainage-mix">' +
                    '<div class="soil-drainage-mix-title">Drainage by area</div>' +
                    '<div class="soil-drainage-chips">' +
                    mix.map(function(item) {
                        const name = item['class'] || '';
                        return '<span class="soil-drainage-chip">' +
                            '<span class="soil-drainage-dot" style="background:' +
                            drainageColor(name) + '"></span>' +
                            escapeHtml(name) + ' <strong>' + fmt(item.pct, 0, '%') +
                            '</strong></span>';
                    }).join('') +
                    '</div></div>';
            }
            document.getElementById('soil-summary').innerHTML = html;
        }

        function featuresFor(id) {
            const ids = id === '__all__' ? soilDetail.order : [id];
            let features = [];
            ids.forEach(function(fid) {
                const collection = soilDetail.soil_types[fid];
                if (collection && collection.features) {
                    features = features.concat(collection.features);
                }
            });
            return features;
        }

        function eachCoord(geometry, callback) {
            if (!geometry) return;
            function walk(node) {
                if (!Array.isArray(node)) return;
                if (typeof node[0] === 'number' && typeof node[1] === 'number') {
                    callback(node);
                    return;
                }
                node.forEach(walk);
            }
            walk(geometry.coordinates || []);
        }

        function soilStyleFor(metric, features) {
            const properties = features.map(function(feature) {
                return feature.properties || {};
            });

            let colorFor = function() { return '#cccccc'; };
            let legendHtml = '';

            if (metric === 'series') {
                const seen = [];
                properties.forEach(function(props) {
                    const name = props.compname || 'Unknown';
                    if (seen.indexOf(name) < 0) seen.push(name);
                });
                seen.sort();
                colorFor = function(props) { return seriesColor(props.compname || 'Unknown'); };
                legendHtml = seen.map(function(name) {
                    return '<span class="soil-legend-item"><span class="soil-swatch" style="background:' +
                        seriesColor(name) + '"></span>' + escapeHtml(name) + '</span>';
                }).join('');
            } else if (metric === 'texture') {
                const seen = [];
                properties.forEach(function(props) {
                    const name = props.texture || 'Unknown';
                    if (seen.indexOf(name) < 0) seen.push(name);
                });
                colorFor = function(props) {
                    return textureColors[props.texture] || '#d5d5d5';
                };
                legendHtml = seen.map(function(name) {
                    const color = textureColors[name] || '#d5d5d5';
                    return '<span class="soil-legend-item"><span class="soil-swatch" style="background:' +
                        color + '"></span>' + escapeHtml(name) + '</span>';
                }).join('');
            } else if (metric === 'drainage') {
                const seen = [];
                properties.forEach(function(props) {
                    const name = props.drain || 'Unknown';
                    if (seen.indexOf(name) < 0) seen.push(name);
                });
                seen.sort(function(a, b) {
                    return drainageFraction(a) - drainageFraction(b);
                });
                const mapping = {};
                seen.forEach(function(name) {
                    mapping[name] = rampColor(DRAINAGE_RAMP, drainageFraction(name));
                });
                colorFor = function(props) {
                    return mapping[props.drain || 'Unknown'] || '#cccccc';
                };
                legendHtml = seen.map(function(name) {
                    return '<span class="soil-legend-item"><span class="soil-swatch" style="background:' +
                        mapping[name] + '"></span>' + escapeHtml(name) + '</span>';
                }).join('');
            } else {
                const values = properties
                    .map(function(props) { return props[metric]; })
                    .filter(function(value) { return value !== null && value !== undefined && !isNaN(value); });
                if (values.length) {
                    const minValue = Math.min.apply(null, values);
                    const maxValue = Math.max.apply(null, values);
                    const span = (maxValue - minValue) || 1;
                    const stops = EARTH_RAMPS[metric] || EARTH_RAMPS.default;
                    const isPh = metric === 'ph';
                    colorFor = function(props) {
                        const value = props[metric];
                        if (value === null || value === undefined || isNaN(value)) return '#d5d5d5';
                        const fraction = isPh
                            ? (value - 5.0) / 4.0
                            : (value - minValue) / span;
                        return rampColor(stops, fraction);
                    };
                    const cfg = SOIL_METRICS[metric] || { label: metric, unit: '', digits: 1 };
                    const rangeText = isPh
                        ? '5.0 (acid) → 7.0 (neutral) → 9.0 (alkaline)'
                        : fmt(minValue, cfg.digits) + cfg.unit +
                            ' → ' + fmt(maxValue, cfg.digits) + cfg.unit;
                    legendHtml = '<span class="soil-legend-item">' +
                        '<span class="soil-gradient" style="background:' +
                        rampGradient(stops) + '"></span>' +
                        '<span>' + cfg.label + ' ' + rangeText + '</span></span>';
                } else {
                    legendHtml = '<span class="soil-empty">No ' + metric + ' values for this view.</span>';
                }
            }

            return { colorFor: colorFor, legendHtml: legendHtml };
        }

        function componentsFor(rows) {
            const order = [];
            const mapping = {};
            rows.forEach(function(row) {
                const name = row.component || 'Unknown';
                if (!mapping[name]) {
                    mapping[name] = [];
                    order.push(name);
                }
                mapping[name].push(row);
            });
            return { order: order, mapping: mapping };
        }

        function renderSoilProfile(id) {
            const profileEl = document.getElementById('soil-profile');
            const legendEl = document.getElementById('soil-profile-legend');

            if (id === '__all__') {
                profileEl.innerHTML = '<p class="soil-empty">Select a single field to view its ' +
                    'soil-pit depth profile. All-fields view intentionally hides the profile ' +
                    'because component mixes differ by field.</p>';
                legendEl.innerHTML = '';
                return;
            }

            const rows = soilDetail.horizons[id] || [];
            if (!rows.length) {
                profileEl.innerHTML = '<p class="soil-empty">No horizon data for this field.</p>';
                legendEl.innerHTML = '';
                return;
            }

            const metric = attrSelect.value;
            const cfg = SOIL_METRICS[metric] || { label: metric, unit: '', digits: 1 };
            const values = rows
                .map(function(row) { return row[metric]; })
                .filter(function(value) { return value !== null && value !== undefined && !isNaN(value); });
            const minValue = values.length ? Math.min.apply(null, values) : 0;
            const maxValue = values.length ? Math.max.apply(null, values) : 1;
            const span = (maxValue - minValue) || 1;
            const maxDepth = Math.max.apply(
                null,
                rows.map(function(row) { return row.bottom_cm || 0; }).concat([30])
            );

            const grouped = componentsFor(rows);

            const axis = ['<div class="soil-depth-axis">'];
            [0, 0.25, 0.5, 0.75, 1].forEach(function(fraction) {
                axis.push('<div class="soil-depth-tick" style="top:' +
                    (fraction * 100).toFixed(1) + '%">' +
                    Math.round(fraction * maxDepth) + ' cm</div>');
            });
            axis.push('</div>');

            const columns = grouped.order.map(function(name) {
                const componentRows = grouped.mapping[name];
                const componentPct = componentRows.reduce(function(best, row) {
                    return Math.max(best, row.component_pct || 0);
                }, 0);
                const drainage = componentRows[0].drainage || '';

                const blocks = componentRows.map(function(row) {
                    const thickness = Math.max(
                        (row.bottom_cm || 0) - (row.top_cm || 0),
                        0
                    );
                    const height = Math.max((thickness / maxDepth) * 100, 1.0);
                    const value = row[metric];
                    const background = (value === null || value === undefined || isNaN(value))
                        ? '#cfcfcf'
                        : brownRamp((value - minValue) / span);
                    const label = (thickness >= 15 && height >= 7) ? (row.texture || '') : '';
                    const tooltip = name + ' · ' + row.top_cm + '–' + row.bottom_cm + ' cm\\n' +
                        (row.texture || '') + '\\n' + cfg.label + ': ' +
                        (value === null || value === undefined || isNaN(value)
                            ? '—'
                            : fmt(value, cfg.digits) + cfg.unit);
                    return '<div class="soil-hz" style="height:' + height.toFixed(2) +
                        '%;background:' + background + '" title="' + escapeHtml(tooltip) +
                        '">' + escapeHtml(label) + '</div>';
                }).join('');

                return '<div class="soil-column"><div class="soil-column-title">' +
                    escapeHtml(name) + '<small>' +
                    (componentPct ? Math.round(componentPct) + '%' : '') +
                    (drainage ? ' · ' + escapeHtml(drainage) : '') +
                    '</small></div><div class="soil-column-body">' + blocks + '</div></div>';
            }).join('');

            profileEl.innerHTML = axis.join('') + '<div class="soil-pit">' + columns + '</div>';
            legendEl.innerHTML = '<span class="soil-legend-item">' +
                '<span class="soil-gradient" style="background:linear-gradient(90deg,#f7f2e8,#6b3d16)"></span>' +
                '<span>' + cfg.label + ' ' + fmt(minValue, cfg.digits) + cfg.unit +
                ' → ' + fmt(maxValue, cfg.digits) + cfg.unit + '</span></span>' +
                '<span class="soil-legend-item">Each column is one SSURGO component; ' +
                'block height is horizon thickness.</span>';
        }

        function rowsFor(id) {
            if (id !== '__all__') return soilDetail.horizons[id] || [];
            let rows = [];
            soilDetail.order.forEach(function(fid) {
                rows = rows.concat(soilDetail.horizons[fid] || []);
            });
            return rows;
        }

        function renderHorizonTable(id) {
            const rows = rowsFor(id);
            const table = document.getElementById('soil-horizon-table');
            if (!rows.length) {
                table.innerHTML = '<tr><td class="soil-empty">No horizon data available.</td></tr>';
                return;
            }
            const showField = id === '__all__';
            const headers = (showField ? ['Field'] : []).concat([
                'Component', 'Map unit', 'Top (cm)', 'Bottom (cm)', 'Thickness (cm)',
                'Texture', 'Clay %', 'Silt %', 'Sand %', 'OM %', 'pH', 'AWC (cm/cm)',
                'CEC (cmol(+)/kg)', 'BD (g/cm³)'
            ]);
            let html = '<thead><tr>' + headers.map(function(header) {
                return '<th>' + header + '</th>';
            }).join('') + '</tr></thead><tbody>';

            rows.forEach(function(row) {
                const cells = (showField ? [row.field_id || ''] : []).concat([
                    row.component || '',
                    row.map_unit || '',
                    fmt(row.top_cm, 0),
                    fmt(row.bottom_cm, 0),
                    fmt(row.thickness_cm, 0),
                    row.texture || '',
                    fmt(row.clay, 1),
                    fmt(row.silt, 1),
                    fmt(row.sand, 1),
                    fmt(row.om, 2),
                    fmt(row.ph, 2),
                    fmt(row.awc, 2),
                    fmt(row.cec, 1),
                    fmt(row.bd, 2)
                ]);
                html += '<tr>' + cells.map(function(cell) {
                    return '<td>' + escapeHtml(cell) + '</td>';
                }).join('') + '</tr>';
            });
            table.innerHTML = html + '</tbody>';
        }

        function renderRestrictions(id) {
            const ids = id === '__all__' ? soilDetail.order : [id];
            let rows = [];
            ids.forEach(function(fid) {
                rows = rows.concat(soilDetail.restrictions[fid] || []);
            });
            const el = document.getElementById('soil-restrictions');

            if (!rows.length) {
                el.innerHTML = '<p class="soil-empty" style="padding:0;">No restrictive features ' +
                    'are recorded in SSURGO for this ' + (id === '__all__' ? 'farm' : 'field') +
                    '. Continue normal rooting-depth scouting.</p>';
                return;
            }

            const showField = id === '__all__';
            let html = '<table class="soil-restriction-table"><thead><tr>' +
                (showField ? '<th>Field</th>' : '') +
                '<th>Component</th><th>Restriction</th><th>Depth (cm)</th>' +
                '<th>Hardness</th></tr></thead><tbody>';
            rows.forEach(function(row) {
                html += '<tr>' +
                    (showField ? '<td>' + escapeHtml(row.field_id) + '</td>' : '') +
                    '<td>' + escapeHtml(row.component) + '</td>' +
                    '<td>' + escapeHtml(row.kind) + '</td>' +
                    '<td>' + fmt(row.top_cm, 0) + '–' + fmt(row.bottom_cm, 0) + '</td>' +
                    '<td>' + escapeHtml(row.hardness) + '</td></tr>';
            });
            el.innerHTML = html + '</tbody></table>';
        }

        function csvEscape(value) {
            if (value === null || value === undefined) return '';
            const text = String(value);
            if (/[",\\n]/.test(text)) return '"' + text.replace(/"/g, '""') + '"';
            return text;
        }

        function downloadSoilCsv() {
            const id = fieldSelect.value;
            if (!id) return;
            const header = [
                'field_id', 'component', 'map_unit', 'component_pct', 'drainage',
                'top_cm', 'bottom_cm', 'thickness_cm', 'texture', 'clay_pct',
                'silt_pct', 'sand_pct', 'om_pct', 'ph', 'awc', 'cec', 'bulk_density'
            ];
            const lines = [header.join(',')];
            const ids = id === '__all__' ? soilDetail.order : [id];
            ids.forEach(function(fid) {
                (soilDetail.horizons[fid] || []).forEach(function(row) {
                    lines.push([
                        fid, row.component, row.map_unit, row.component_pct, row.drainage,
                        row.top_cm, row.bottom_cm, row.thickness_cm, row.texture, row.clay,
                        row.silt, row.sand, row.om, row.ph, row.awc, row.cec, row.bd
                    ].map(csvEscape).join(','));
                });
            });
            const blob = new Blob([lines.join('\\n')], { type: 'text/csv;charset=utf-8;' });
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = 'ssurgo_horizons_' +
                (id === '__all__' ? 'all_fields' : id) + '.csv';
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            URL.revokeObjectURL(url);
        }

        function updateSoilDetail() {
            const id = fieldSelect.value;
            const emptyEl = document.getElementById('field-detail-empty');
            const bodyEl = document.getElementById('field-detail-body');
            const csvBtn = document.getElementById('soil-csv-btn');
            if (!id) {
                if (emptyEl) emptyEl.style.display = '';
                if (bodyEl) bodyEl.style.display = 'none';
                if (csvBtn) csvBtn.disabled = true;
                updateMapSelection();
                return;
            }
            if (emptyEl) emptyEl.style.display = 'none';
            if (bodyEl) bodyEl.style.display = '';
            if (csvBtn) csvBtn.disabled = false;
            renderSoilSummary(id);
            renderSoilProfile(id);
            renderHorizonTable(id);
            renderRestrictions(id);
            updateMapSelection();
        }

        const SOIL_LAYER_TITLES = {
            series: 'Soil series', texture: 'Texture class', drainage: 'Drainage class',
            clay: 'Clay %', silt: 'Silt %', sand: 'Sand %', om: 'Organic matter %',
            ph: 'pH', awc: 'AWC', cec: 'CEC'
        };

        function mapParseColor(value) {
            if (!value) return [128, 128, 128];
            const text = String(value).trim();
            if (text.charAt(0) === '#') {
                let hex = text.substring(1);
                if (hex.length === 3) {
                    hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
                }
                return [
                    parseInt(hex.substring(0, 2), 16),
                    parseInt(hex.substring(2, 4), 16),
                    parseInt(hex.substring(4, 6), 16)
                ];
            }
            const match = text.match(/rgba?\\(([^)]+)\\)/);
            if (match) {
                const parts = match[1].split(',').map(Number);
                return [parts[0] || 0, parts[1] || 0, parts[2] || 0];
            }
            return [128, 128, 128];
        }

        function mapScaleColor(fraction, scale) {
            if (!Array.isArray(scale) || !scale.length) return 'rgb(200,200,200)';
            if (!Array.isArray(scale[0])) return 'rgb(200,200,200)';
            const t = Math.max(0, Math.min(1, fraction));
            let index = 0;
            while (index < scale.length - 2 && t > scale[index + 1][0]) index += 1;
            const low = scale[index];
            const high = scale[index + 1] || low;
            const span = (high[0] - low[0]) || 1;
            const local = Math.max(0, Math.min(1, (t - low[0]) / span));
            const a = mapParseColor(low[1]);
            const b = mapParseColor(high[1]);
            const channels = a.map(function(channel, i) {
                return Math.round(channel + (b[i] - channel) * local);
            });
            return 'rgb(' + channels.join(',') + ')';
        }

        function mapExtentFor(features) {
            let minLon = Infinity, maxLon = -Infinity;
            let minLat = Infinity, maxLat = -Infinity;
            features.forEach(function(feature) {
                eachCoord(feature.geometry, function(coord) {
                    if (coord[0] < minLon) minLon = coord[0];
                    if (coord[0] > maxLon) maxLon = coord[0];
                    if (coord[1] < minLat) minLat = coord[1];
                    if (coord[1] > maxLat) maxLat = coord[1];
                });
            });
            return [minLon, minLat, maxLon, maxLat];
        }

        function mapPathFor(geometry, project) {
            if (!geometry) return '';
            const polygons = geometry.type === 'Polygon'
                ? [geometry.coordinates]
                : (geometry.type === 'MultiPolygon' ? geometry.coordinates : []);
            const parts = [];
            polygons.forEach(function(polygon) {
                (polygon || []).forEach(function(ring) {
                    if (!ring || ring.length < 3) return;
                    parts.push(ring.map(function(coord, index) {
                        const pt = project(coord);
                        return (index === 0 ? 'M' : 'L') +
                            pt[0].toFixed(2) + ' ' + pt[1].toFixed(2);
                    }).join(' ') + ' Z');
                });
            });
            return parts.join(' ');
        }

        function mapProjectorFor(features) {
            const extent = mapExtentFor(features);
            if (!isFinite(extent[0]) || !isFinite(extent[1])) return null;
            const minLon = extent[0], minLat = extent[1];
            const maxLon = extent[2], maxLat = extent[3];
            const spanLon = Math.max(maxLon - minLon, 1e-9);
            const spanLat = Math.max(maxLat - minLat, 1e-9);
            const minLonV = minLon - spanLon * 0.08;
            const maxLonV = maxLon + spanLon * 0.08;
            const minLatV = minLat - spanLat * 0.08;
            const maxLatV = maxLat + spanLat * 0.08;
            const W = 760, H = 500, PAD = 16, LEGEND_W = 82;
            const midLat = (minLat + maxLat) / 2;
            const lonScale = Math.max(Math.cos(midLat * Math.PI / 180), 0.01);
            const width = (maxLonV - minLonV) * lonScale;
            const height = maxLatV - minLatV;
            const availW = W - 2 * PAD - LEGEND_W;
            const availH = H - 2 * PAD;
            const scale = Math.min(availW / width, availH / height);
            const offsetX = PAD + (availW - width * scale) / 2;
            const offsetY = PAD + (availH - height * scale) / 2;
            return {
                W: W, H: H, PAD: PAD, LEGEND_W: LEGEND_W,
                project: function(coord) {
                    return [
                        offsetX + (coord[0] - minLonV) * lonScale * scale,
                        H - (offsetY + (coord[1] - minLatV) * scale)
                    ];
                }
            };
        }

        function pushMapBasemap(parts, basemap, projector) {
            if (basemap && basemap.uri && basemap.bounds) {
                const b = basemap.bounds;
                const topLeft = projector.project([b[0], b[3]]);
                const bottomRight = projector.project([b[2], b[1]]);
                const imgW = bottomRight[0] - topLeft[0];
                const imgH = bottomRight[1] - topLeft[1];
                if (imgW > 0 && imgH > 0) {
                    parts.push('<image href="' + basemap.uri + '" x="' +
                        topLeft[0].toFixed(2) + '" y="' + topLeft[1].toFixed(2) +
                        '" width="' + imgW.toFixed(2) + '" height="' + imgH.toFixed(2) +
                        '" opacity="0.8" preserveAspectRatio="none"/>');
                    return;
                }
            }
            parts.push('<rect x="0" y="0" width="' + projector.W + '" height="' +
                projector.H + '" fill="#f1f2ec"/>');
        }

        function pushMapLabels(parts, labelTrace, projector) {
            (labelTrace.lon || []).forEach(function(lon, i) {
                const lat = (labelTrace.lat || [])[i];
                const text = (labelTrace.text || [])[i];
                if (lat === undefined || !text) return;
                const pt = projector.project([lon, lat]);
                parts.push('<text x="' + pt[0].toFixed(1) + '" y="' + pt[1].toFixed(1) +
                    '" text-anchor="middle" dominant-baseline="middle" font-size="11" ' +
                    'font-weight="700" fill="#ffffff" stroke="#17324d" ' +
                    'stroke-width="2.6" paint-order="stroke" stroke-linejoin="round" ' +
                    'pointer-events="none">' + escapeHtml(text) + '</text>');
            });
        }

        function pushMapAttribution(parts, basemap, projector) {
            if (!basemap || !basemap.attribution) return;
            parts.push('<text x="' + projector.PAD + '" y="' + (projector.H - 8) +
                '" font-size="9" fill="#ffffff" stroke="#1b1b1b" stroke-width="1.8" ' +
                'stroke-opacity="0.6" paint-order="stroke" pointer-events="none">' +
                escapeHtml(basemap.attribution) + '</text>');
        }

        function mapLabelTraceFor(fig) {
            if (!fig || !fig.data) return { lon: [], lat: [], text: [] };
            return fig.data.find(function(trace) {
                return trace.type === 'scattergeo' && trace.mode === 'text';
            }) || { lon: [], lat: [], text: [] };
        }

        function mapFieldLayersFor(fig) {
            const layers = {};
            if (!fig || !fig.data) return layers;
            const menus = (fig.layout && fig.layout.updatemenus) || [];
            const buttons = (menus[0] && menus[0].buttons) || [];
            buttons.forEach(function(btn, index) {
                const args = btn.args || [];
                const visible = (args[0] && args[0].visible) || [];
                for (let i = 0; i < fig.data.length; i++) {
                    const trace = fig.data[i];
                    if (visible[i] && trace.type === 'choropleth') {
                        layers['field:' + index] = {
                            label: btn.label || trace.name || 'Layer',
                            trace: trace
                        };
                        return;
                    }
                }
            });
            if (!Object.keys(layers).length) {
                fig.data.forEach(function(trace, index) {
                    if (trace.type === 'choropleth') {
                        layers['field:' + index] = {
                            label: trace.name || 'Layer',
                            trace: trace
                        };
                    }
                });
            }
            return layers;
        }

        function updateMapSelection() {
            const el = document.getElementById('fig-map');
            if (!el) return;
            const id = fieldSelect.value;
            const active = id && id !== '__all__' ? id : '';
            el.querySelectorAll('[data-field]').forEach(function(node) {
                node.classList.toggle('selected', active !== '' &&
                    node.getAttribute('data-field') === active);
            });
        }

        function drawFieldMapLayer(el, legendEl, layer, labelTrace, basemap) {
            const trace = layer.trace;
            const features = (trace.geojson && trace.geojson.features) || [];
            if (!features.length) {
                el.innerHTML = '<p class="figure-fallback">No field boundaries available.</p>';
                if (legendEl) legendEl.innerHTML = '';
                return;
            }
            const projector = mapProjectorFor(features);
            if (!projector) {
                el.innerHTML = '<p class="figure-fallback">Field coordinates unavailable.</p>';
                if (legendEl) legendEl.innerHTML = '';
                return;
            }
            const W = projector.W, H = projector.H;
            const zByLocation = {};
            const cdByLocation = {};
            (trace.locations || []).forEach(function(loc, i) {
                zByLocation[loc] = trace.z ? trace.z[i] : null;
                cdByLocation[loc] = trace.customdata ? trace.customdata[i] : null;
            });
            const zmin = trace.zmin == null ? 0 : Number(trace.zmin);
            const zmax = trace.zmax == null ? 100 : Number(trace.zmax);
            const zspan = (zmax - zmin) || 1;
            const meta = trace.meta || {};
            const digits = meta.digits == null ? 1 : Number(meta.digits);
            const unit = meta.unit || '';
            const scaleStops = trace.colorscale || [];

            const parts = [];
            parts.push('<svg viewBox="0 0 ' + W + ' ' + H +
                '" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Field map">');
            pushMapBasemap(parts, basemap, projector);
            features.forEach(function(feature) {
                const props = feature.properties || {};
                const fieldId = props.field_id || props.id || '';
                const path = mapPathFor(feature.geometry, projector.project);
                if (!path) return;
                const zValue = zByLocation[fieldId];
                const fill = (zValue === null || zValue === undefined || isNaN(zValue))
                    ? '#cfcfcf'
                    : mapScaleColor((Number(zValue) - zmin) / zspan, scaleStops);
                const custom = cdByLocation[fieldId];
                let tooltip = fieldId + '\\n' + (trace.name || layer.label) + ': ' +
                    (zValue === null || zValue === undefined || isNaN(zValue)
                        ? '—'
                        : Number(zValue).toFixed(digits) + unit);
                if (custom !== null && custom !== undefined && custom !== '') {
                    tooltip += meta.custom === 'rank'
                        ? ' (rank ' + custom + ')'
                        : ' (' + custom + ')';
                }
                parts.push('<path d="' + path + '" fill="' + fill +
                    '" fill-opacity="0.86" fill-rule="evenodd" stroke="#ffffff" ' +
                    'stroke-width="1.5" data-field="' + escapeHtml(fieldId) + '">' +
                    '<title>' + escapeHtml(tooltip) + '</title></path>');
            });
            pushMapLabels(parts, labelTrace, projector);

            // Vertical colorbar/legend on the right.
            const barX = W - 64;
            const barY = 56;
            const barH = H - 130;
            const barW = 14;
            const gradStops = (Array.isArray(scaleStops) ? scaleStops : []).map(function(stop) {
                return '<stop offset="' + (Number(stop[0]) * 100).toFixed(1) +
                    '%" stop-color="' + stop[1] + '"/>';
            }).join('');
            parts.push('<defs><linearGradient id="field-map-grad" x1="0" y1="1" x2="0" y2="0">' +
                gradStops + '</linearGradient></defs>');
            parts.push('<rect x="' + barX + '" y="' + barY + '" width="' + barW +
                '" height="' + barH + '" fill="url(#field-map-grad)" stroke="#ffffff" ' +
                'stroke-width="1.2" rx="2"/>');
            [0, 0.5, 1].forEach(function(frac) {
                const y = barY + barH * (1 - frac);
                const value = zmin + zspan * frac;
                const label = value.toFixed(frac === 0.5 && zspan <= 1 ? 2 : 0);
                parts.push('<line x1="' + (barX + barW) + '" x2="' + (barX + barW + 4) +
                    '" y1="' + y.toFixed(1) + '" y2="' + y.toFixed(1) +
                    '" stroke="#ffffff" stroke-width="1"/>');
                parts.push('<text x="' + (barX + barW + 7) + '" y="' + (y + 3).toFixed(1) +
                    '" font-size="10" fill="#ffffff" stroke="#17324d" stroke-width="2" ' +
                    'paint-order="stroke" stroke-linejoin="round">' + label + '</text>');
            });
            parts.push('<text x="' + projector.PAD + '" y="' + (projector.PAD + 12) +
                '" font-size="12" font-weight="700" fill="#ffffff" stroke="#17324d" ' +
                'stroke-width="2.6" paint-order="stroke" stroke-linejoin="round">' +
                escapeHtml(trace.name || layer.label) + '</text>');
            pushMapAttribution(parts, basemap, projector);
            parts.push('</svg>');
            el.innerHTML = parts.join('');
            if (legendEl) legendEl.innerHTML = '';
            updateMapSelection();
        }

        function drawSoilMapLayer(el, legendEl, metric, labelTrace, basemap) {
            const features = featuresFor('__all__');
            if (!features.length) {
                el.innerHTML = '<p class="figure-fallback">No soil polygons available.</p>';
                if (legendEl) legendEl.innerHTML = '';
                return;
            }
            const projector = mapProjectorFor(features);
            if (!projector) {
                el.innerHTML = '<p class="figure-fallback">Soil polygon coordinates unavailable.</p>';
                if (legendEl) legendEl.innerHTML = '';
                return;
            }
            const style = soilStyleFor(metric, features);
            const W = projector.W, H = projector.H;
            const parts = [];
            parts.push('<svg viewBox="0 0 ' + W + ' ' + H +
                '" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Soil-type map">');
            pushMapBasemap(parts, basemap, projector);
            features.forEach(function(feature) {
                const props = feature.properties || {};
                const path = mapPathFor(feature.geometry, projector.project);
                if (!path) return;
                const fill = style.colorFor(props);
                const fieldId = props.field_id || '';
                const titleLines = [(props.compname || 'Unknown soil')];
                if (fieldId) titleLines[0] = 'Field ' + fieldId + ' · ' + titleLines[0];
                if (props.texture) titleLines.push('Texture: ' + props.texture);
                if (props.share != null) titleLines.push('Share of field: ' + props.share + '%');
                if (props.clay != null) {
                    titleLines.push('Clay ' + props.clay + '% · Silt ' + props.silt +
                        '% · Sand ' + props.sand + '%');
                }
                if (props.om != null) titleLines.push('OM ' + props.om + '% · pH ' + props.ph);
                if (props.awc != null) {
                    titleLines.push('AWC ' + props.awc + ' cm/cm · CEC ' +
                        props.cec + ' cmol(+)/kg');
                }
                parts.push('<path d="' + path + '" fill="' + fill +
                    '" fill-opacity="0.88" fill-rule="evenodd" stroke="#ffffff" ' +
                    'stroke-width="0.8" data-field="' + escapeHtml(fieldId) + '">' +
                    '<title>' + escapeHtml(titleLines.join('\\n')) + '</title></path>');
            });
            pushMapLabels(parts, labelTrace, projector);
            const title = SOIL_LAYER_TITLES[metric] || metric;
            parts.push('<text x="' + projector.PAD + '" y="' + (projector.PAD + 12) +
                '" font-size="12" font-weight="700" fill="#ffffff" stroke="#17324d" ' +
                'stroke-width="2.6" paint-order="stroke" stroke-linejoin="round">' +
                escapeHtml(title + ' (SSURGO)') + '</text>');
            pushMapAttribution(parts, basemap, projector);
            parts.push('</svg>');
            el.innerHTML = parts.join('');
            if (legendEl) legendEl.innerHTML = style.legendHtml;
            updateMapSelection();
        }

        function renderFieldMap() {
            const el = document.getElementById('fig-map');
            if (!el) return;
            const legendEl = document.getElementById('fig-map-legend');
            const select = document.getElementById('field-map-layer');
            const fig = (typeof figuresData !== 'undefined') ? figuresData.field_map : null;
            const layers = mapFieldLayersFor(fig);
            const labelTrace = mapLabelTraceFor(fig);
            const basemap = soilDetail.basemap;

            if (!select) return;

            function draw() {
                const value = select.value || '';
                if (value.indexOf('soil:') === 0) {
                    drawSoilMapLayer(el, legendEl, value.substring(5), labelTrace, basemap);
                    return;
                }
                const layer = layers[value] || layers[Object.keys(layers)[0]];
                if (!layer) {
                    el.innerHTML = '<p class="figure-fallback">Figure unavailable for this grower.</p>';
                    if (legendEl) legendEl.innerHTML = '';
                    return;
                }
                drawFieldMapLayer(el, legendEl, layer, labelTrace, basemap);
            }

            if (!el.__mapClickBound) {
                el.__mapClickBound = true;
                el.addEventListener('click', function(ev) {
                    const target = ev.target && ev.target.closest
                        ? ev.target.closest('[data-field]') : null;
                    if (!target) return;
                    const fieldId = target.getAttribute('data-field');
                    if (!fieldId) return;
                    fieldSelect.value = fieldId;
                    updateSoilDetail();
                });
            }
            if (!select.__mapChangeBound) {
                select.__mapChangeBound = true;
                select.addEventListener('change', draw);
            }
            draw();
        }

        buildFieldSelect();
        fieldSelect.addEventListener('change', updateSoilDetail);
        attrSelect.addEventListener('change', function() {
            if (fieldSelect.value) renderSoilProfile(fieldSelect.value);
        });
        document.getElementById('soil-csv-btn').addEventListener('click', downloadSoilCsv);
        renderFieldMap();
        updateSoilDetail();

    </script>
    """

    soil_script = soil_script.replace("__SOIL_DETAIL_JSON__", soil_detail_js)
    soil_script = soil_script.replace("__TEXTURE_COLORS_JSON__", json.dumps(TEXTURE_CLASS_COLORS))

    risk_caveat = (
        "Analyst index; not used for the grower brief above. Higher score = more "
        "attention needed. Positive NDVI gap = better canopy than crop peers."
    )
    if not field_brief:
        risk_caveat = (
            "Analyst index. Higher score = more attention needed. Positive NDVI "
            "gap = better canopy than crop peers."
        )

    story = (field_brief or {}).get("story") or {}
    story_label = story.get("label") or "Soil story"
    story_caption = story.get(
        "caption", "Darker = higher value; hover for the field reading and rating."
    )

    # The SSURGO Suitability component chart only carries signal when soils
    # differ across fields. Callers can omit the "soil" figure to hide the
    # card and let the field map take the full row.
    has_soil_figure = figures.get("soil") is not None
    soil_figure_card_html = ""
    if has_soil_figure:
        soil_figure_card_html = """
            <div class="col-lg-12">
                <div class="figure-card">
                    <div class="figure-card-header">
                        <h3>🗂️ SSURGO Suitability (custom)</h3>
                    </div>
                    <div class="figure-card-body">
                        <div id="fig-soil" class="figure-container"></div>
                        <small class="text-muted">
                            Custom weighted index from SSURGO survey data: organic matter,
                            CEC, available water, drainage class, pH, and erosion risk.
                            This is a relative screen, not a validated soil-health score.
                        </small>
                    </div>
                </div>
            </div>
        """

    # Same rule for the suitability score table: hide it when the soil
    # suitability card is suppressed and let the risk table take the row.
    risk_table_col_class = "col-lg-6" if has_soil_figure else "col-lg-12"
    soil_table_card_html = ""
    if has_soil_figure:
        soil_table_card_html = f"""
            <div class="col-lg-6">
                <div class="figure-card">
                    <div class="figure-card-header">
                        <h3>🧮 SSURGO Suitability (custom)</h3>
                    </div>
                    <div class="figure-card-body">
                        {soil_table_html}
                        <div class="caveat-box">
                            <p>Custom relative index from USDA SSURGO survey data. This is
                            a relative screen, not a lab-based soil-health score.</p>
                        </div>
                    </div>
                </div>
            </div>
        """

    detail_sections_html = f"""
         <!-- Main row: Field Map (left 50%) + Climate & NDVI (right 50%) -->
         <div class="row main-split-row">
             <div class="col-lg-6">
                 <div class="figure-card" id="map-card">
                     <div class="figure-card-header">
                         <div class="card-head-flex">
                             <h3>🗺️ Field Map</h3>
                             <div class="soil-control">
                                 <label for="field-map-layer">Layer</label>
                                 <select id="field-map-layer" aria-label="Field map layer">
                                     {field_map_layer_options}
                                 </select>
                             </div>
                         </div>
                     </div>
                     <div class="figure-card-body">
                         <div id="fig-map" class="figure-container"></div>
                         <div id="fig-map-legend" class="soil-map-legend"></div>
                         <small class="text-muted">
                             Default layer: {story_label}. {story_caption}
                             Use the dropdown to switch field metrics or color the map
                             by a soil attribute. Click a field to load its SSURGO soil
                             details in the Field Details panel below. Field IDs are
                             labelled on the map. Satellite imagery is embedded in the
                             file, so no network requests are made at view time.
                         </small>
                     </div>
                 </div>
             </div>

             <div class="col-lg-6">
                 <div class="climate-ndvi-scroll">
                     <div class="figure-card">
                         <div class="figure-card-header">
                             <h3>🌧️ Climate Context</h3>
                         </div>
                         <div class="figure-card-body">
                             <div id="fig-climate" class="figure-container"></div>
                             <small class="text-muted">
                                 Farm-level weather: growing-season precipitation and GDD units
                                 (heat for maturity); heat days show extreme-temperature stress.
                                 Weather is uniform across fields in this demo and shown for context only;
                                 it is not a field-level risk driver.
                             </small>
                         </div>
                     </div>

                     <div class="figure-card">
                         <div class="figure-card-header">
                             <h3>📈 NDVI Variability</h3>
                         </div>
                         <div class="figure-card-body">
                             <div id="fig-ndvi" class="figure-container"></div>
                             <small class="text-muted">
                                 Field-by-year vegetation index of growing-season composite
                                 means (not crop-adjusted).
                                 Low NDVI or high variability may indicate stress or management
                                 differences. Corn/Soybean season counts vary by field; fewer than
                                 three seasons is low-confidence. Cross-year change also reflects
                                 crop rotation and differing scene counts and dates, so compare
                                 fields within one season rather than across years.
                             </small>
                         </div>
                     </div>
                 </div>
             </div>
         </div>

         <!-- Full-width Field Details panel -->
         {soil_card_html}

         {soil_figure_card_html}

         <!-- Transparent SSURGO constraint profile (full width) -->
        {constraint_card_html}

        <!-- USDA texture triangle (full width) -->
        {texture_card_html}

        <!-- Scores Tables -->
        <div class="row">
            {soil_table_card_html}
            <div class="{risk_table_col_class}">
                <div class="figure-card">
                    <div class="figure-card-header">
                        <h3>⚠️ Field Risk Index</h3>
                    </div>
                    <div class="figure-card-body">
                        {risk_table_html}
                        <div class="caveat-box">
                            <p>{risk_caveat}</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>

    """

    if field_brief and brief_style == "trends":
        main_body_html = (
            _build_trends_html(field_brief)
            + '<div class="appendix-body" id="appendix">'
            + _build_brief_drainage_loss_html(field_brief)
            + _build_brief_drainage_mix_html(field_brief)
            + detail_sections_html
            + _build_methods_html(narrative)
            + "</div>"
        )
    elif field_brief:
        main_body_html = (
            _build_field_brief_html(field_brief)
            + '<div class="appendix-body" id="appendix">'
            + _build_brief_drainage_mix_html(field_brief)
            + detail_sections_html
            + _build_methods_html(narrative)
            + "</div>"
        )
    else:
        main_body_html = narrative_html + detail_sections_html

    body_class = ' class="trends-page"' if field_brief and brief_style == "trends" else ""
    header_html = "" if field_brief else f"""
    <!-- Header -->
    <div class="header">
        <div class="container-lg">
            <h1>{grower_label}</h1>
            <div class="subtitle">
                📍 {region_label}
                &nbsp;|&nbsp; 🗄️ {len(ctx.fields)} field(s)
            </div>
        </div>
    </div>
"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Row Crop Intelligence Dashboard - {grower_label}</title>
    <style>
        *, *::before, *::after {{ box-sizing: border-box; }}

        :root {{
            --primary-color: #2c5aa0;
            --secondary-color: #d4a574;
            --success-color: #27ae60;
            --warning-color: #e8882a;
            --danger-color: #c0392b;
            --light-bg: #f8f9fa;
        }}

        body {{
            margin: 0;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background-color: var(--light-bg);
            color: #333;
        }}

        /* ----- Minimal grid / utility classes (replaces Bootstrap) ----- */
        .container-lg {{
            width: 100%;
            max-width: 1400px;
            margin: 0 auto;
            padding: 0 1rem;
        }}

        .row {{
            display: flex;
            flex-wrap: wrap;
            margin: 0 -0.75rem;
        }}

        .row > [class*="col-"] {{
            width: 100%;
            padding: 0 0.75rem;
        }}

        @media (min-width: 992px) {{
            .col-lg-4 {{ width: 33.3333%; }}
            .col-lg-6 {{ width: 50%; }}
            .col-lg-8 {{ width: 66.6667%; }}
            .row > .col-lg-4 {{ width: 33.3333%; }}
            .row > .col-lg-6 {{ width: 50%; }}
            .row > .col-lg-8 {{ width: 66.6667%; }}
        }}
        .climate-ndvi-scroll {{
            display: flex;
            flex-direction: column;
            gap: 2rem;
        }}

        .climate-ndvi-scroll > .figure-card {{
            margin-bottom: 0;
        }}

        #map-card {{
            display: flex;
            flex-direction: column;
            height: 100%;
        }}

        @media (min-width: 992px) {{
            .main-split-row {{
                align-items: stretch;
            }}

            .main-split-row > .col-lg-6:last-child {{
                position: relative;
                min-width: 0;
            }}

            .main-split-row .climate-ndvi-scroll {{
                position: absolute;
                inset: 0 0.75rem;
                overflow-y: auto;
                padding-right: 0.25rem;
            }}
        }}

        .text-muted {{ color: #6c757d; }}
        .no-print {{ }}

        /* ----- Navigation / buttons ----- */
        .navbar {{
            background: linear-gradient(135deg, var(--primary-color) 0%, #1e3a5f 100%);
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            color: #fff;
            padding: 0.6rem 0;
        }}

        .navbar .container-lg {{
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 0.5rem;
        }}

        .navbar-brand {{
            font-weight: 700;
            font-size: 1.3rem;
            letter-spacing: 0.5px;
            color: #fff;
        }}

        .btn {{
            display: inline-block;
            border: 1px solid #ddd;
            border-radius: 4px;
            cursor: pointer;
            font-family: inherit;
        }}

        .btn-light {{ background: #fff; color: #111; }}
        .btn-sm {{ padding: 0.35rem 0.7rem; font-size: 0.85rem; }}

        /* ----- Header ----- */
        .header {{
            background: linear-gradient(135deg, var(--primary-color) 0%, #1e3a5f 100%);
            color: white;
            padding: 2rem 0;
            margin-bottom: 2rem;
            border-bottom: 4px solid var(--secondary-color);
        }}

        .header h1 {{
            font-weight: 700;
            margin: 0 0 0.5rem 0;
            font-size: 2rem;
        }}

        .header .subtitle {{ font-size: 1.1rem; opacity: 0.9; }}

        /* ----- Figure cards ----- */
        .figure-card {{
            background: white;
            border-radius: 8px;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            padding: 0;
            margin-bottom: 2rem;
            transition: transform 0.3s, box-shadow 0.3s;
        }}

        .figure-card:hover {{
            transform: translateY(-2px);
            box-shadow: 0 4px 16px rgba(0,0,0,0.12);
        }}

        .figure-card-header {{
            background: linear-gradient(135deg, var(--primary-color) 0%, #1e3a5f 100%);
            color: white;
            padding: 0.5rem 1.5rem;
            border-bottom: 3px solid var(--secondary-color);
        }}

        .figure-card-header h3 {{
            margin: 0;
            font-size: 1.2rem;
            font-weight: 600;
        }}

        .figure-card-body {{ padding: 1.5rem; position: relative; }}

        .figure-container {{
            width: 100%;
            min-height: 400px;
            background: white;
        }}
        #fig-texture {{ position: relative; }}
        .texture-controls {{
            display: flex;
            align-items: center;
            gap: 0.5rem;
            flex-wrap: wrap;
        }}
        .texture-toggle {{
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            font-size: 0.78rem;
            color: #fff;
            white-space: nowrap;
        }}
        .texture-band-legend {{
            display: flex;
            gap: 0.9rem;
            flex-wrap: wrap;
            margin-top: 0.35rem;
            font-size: 0.7rem;
            color: #7a6a58;
        }}
        .texture-band-legend i {{
            display: inline-block;
            width: 10px;
            height: 10px;
            margin-right: 0.25rem;
            border-radius: 50%;
        }}
        .texture-toggle input {{ margin: 0; }}
        .texture-callout {{
            position: absolute;
            z-index: 30;
            display: none;
            max-width: 280px;
            padding: 0.5rem 0.65rem;
            background: #fffaf0;
            border: 1px solid #c9b79a;
            border-radius: 6px;
            box-shadow: 0 6px 18px rgba(60,40,20,0.18);
            color: #3d2c1f;
            font-size: 0.72rem;
            line-height: 1.4;
            pointer-events: none;
        }}
        .texture-callout h5 {{
            margin: 0 0 0.15rem;
            font-size: 0.76rem;
            color: #1e3a5f;
        }}
        .texture-callout .tc-class {{
            font-weight: 600;
            margin: 0.1rem 0;
        }}
        .texture-callout .tc-meta {{
            margin-top: 0.15rem;
            font-size: 0.66rem;
            color: #7a6a58;
        }}
        .texture-callout::after {{
            content: '';
            position: absolute;
            width: 10px;
            height: 10px;
            background: #fffaf0;
        }}
        .texture-callout[data-dir="below"]::after {{
            bottom: -6px;
            left: var(--tail-x, 18px);
            transform: rotate(45deg);
            border-right: 1px solid #c9b79a;
            border-bottom: 1px solid #c9b79a;
        }}
        .texture-callout[data-dir="above"]::after {{
            top: -6px;
            left: var(--tail-x, 18px);
            transform: rotate(-135deg);
            border-right: 1px solid #c9b79a;
            border-bottom: 1px solid #c9b79a;
        }}

        .figure-fallback {{
            padding: 2rem;
            color: #888;
            text-align: center;
        }}

        /* ----- Narrative blocks ----- */
        .narrative-section {{
            background: white;
            border-radius: 8px;
            padding: 2rem;
            margin-bottom: 2rem;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
            border-left: 4px solid var(--secondary-color);
        }}

        .narrative-section h3 {{
            color: var(--primary-color);
            font-weight: 600;
            margin: 0 0 1rem 0;
            font-size: 1.3rem;
        }}

        .narrative-section p {{ line-height: 1.6; margin: 0.5rem 0; }}

        .field-item {{
            padding: 1rem;
            border-left: 3px solid var(--primary-color);
            background-color: var(--light-bg);
            margin-bottom: 0.8rem;
            border-radius: 4px;
        }}

        .field-item strong {{ color: var(--primary-color); }}

        .caveat-box {{
            background-color: #fff3cd;
            border: 1px solid #ffc107;
            border-radius: 4px;
            padding: 1rem;
            margin-top: 1rem;
        }}

        .caveat-box p {{ margin: 0.5rem 0; font-size: 0.9rem; }}

        .caveat-box p:before {{ content: "\\26A0  "; font-weight: 600; }}

        /* ----- Tables ----- */
        .score-table {{
            width: 100%;
            font-size: 0.9rem;
            border-collapse: collapse;
        }}

        .score-table thead {{ background-color: var(--light-bg); }}

        .score-table th {{
            font-weight: 600;
            color: var(--primary-color);
            border-bottom: 2px solid var(--secondary-color);
            padding: 0.75rem;
            text-align: left;
        }}

        .score-table td {{
            padding: 0.6rem 0.75rem;
            border-bottom: 1px solid #e0e0e0;
        }}

        /* ----- Footer ----- */
        .footer {{
            background-color: #f0f0f0;
            border-top: 1px solid #ddd;
            padding: 2rem 0;
            margin-top: 3rem;
            text-align: center;
            font-size: 0.9rem;
            color: #666;
        }}

        @media (max-width: 768px) {{
            .header h1 {{ font-size: 1.5rem; }}
            .figure-container {{ min-height: 300px; }}
            .score-table {{ font-size: 0.8rem; }}
            .score-table th, .score-table td {{ padding: 0.4rem; }}
        }}

        @media print {{
            .no-print {{ display: none; }}
        }}

        {extra_css}
    </style>
</head>
<body{body_class}>
    <!-- Navigation -->
    <nav class="navbar">
        <div class="container-lg">
            <span class="navbar-brand">🌿 Row Crop Intelligence</span>
            <button class="btn btn-sm btn-light no-print" onclick="window.print()">
                ⬇️ Export PDF
            </button>
        </div>
    </nav>

{header_html}
    <!-- Main Content -->
    <div class="container-lg" style="padding-bottom: 2rem;">

        {main_body_html}

    </div>

    <!-- Footer -->
    <div class="footer">
        <div class="container-lg">
            <p><strong>Row Crop Intelligence Dashboard</strong> |
            Generated for decision-support planning only.
            Ground-truth with field scouting and professional agronomic advice before action.</p>
            <p style="margin-top: 1rem; font-size: 0.85rem;">
                Data sources: USDA SSURGO (soil), Sentinel-2 &amp; Landsat (satellite),
                NASA POWER (weather). This report is fully self-contained and works offline.
            </p>
        </div>
    </div>

    <!-- Inlined Plotly.js (no CDN) -->
    <script>{plotly_js}</script>

    <!-- Figure rendering -->
    <script>
        const figuresData = {figures_js};

        function renderFigure(name, elementId) {{
            const el = document.getElementById(elementId);
            if (!el) return;
            const fig = figuresData[name];
            if (fig && fig.data && fig.data.length) {{
                const config = name === 'texture'
                    ? {{responsive: true, displayModeBar: true, scrollZoom: true,
                        displaylogo: false, doubleClick: 'reset'}}
                    : (name === 'brief_season' || name === 'brief_drainage_loss'
                        || name === 'brief_drainage_mix'
                        || name === 'trends_canopy' || name === 'trends_rain')
                        ? {{responsive: true, displayModeBar: false}}
                        : {{responsive: true, displayModeBar: true}};
                Plotly.newPlot(el, fig.data, fig.layout, config);
            }} else {{
                el.innerHTML = '<p class="figure-fallback">Figure unavailable for this grower.</p>';
            }}
        }}

        renderFigure('ndvi', 'fig-ndvi');
        renderFigure('climate', 'fig-climate');
        // The field map is drawn as an inline SVG in the soil-detail script so
        // it can share the embedded satellite backdrop with the soil-type map.
        renderFigure('soil', 'fig-soil');
        renderFigure('texture', 'fig-texture');
        renderFigure('constraints', 'fig-constraints');
        renderFigure('brief_season', 'fig-brief-season');
        renderFigure('brief_drainage_mix', 'fig-brief-drainage-mix');
        renderFigure('brief_drainage_loss', 'fig-brief-drainage-loss');
        renderFigure('trends_canopy', 'fig-trends-canopy');
        renderFigure('trends_rain', 'fig-trends-rain');

        // Everything is on one page; resize figures before printing.
        window.addEventListener('beforeprint', () => {{
            document.querySelectorAll('.js-plotly-plot').forEach(el => Plotly.Plots.resize(el));
        }});

        function initTextureControls() {{
            const depthSelect = document.getElementById('texture-depth-select');
            const fieldSelect = document.getElementById('texture-field-select');
            const horizonToggle = document.getElementById('texture-horizons');
            const fitBtn = document.getElementById('texture-fit');
            const resetBtn = document.getElementById('texture-reset');
            const plotEl = document.getElementById('fig-texture');
            const fig = figuresData.texture;
            const detail = fig && fig.layout && fig.layout.meta
                ? fig.layout.meta.textureDetail
                : null;
            if (!depthSelect || !fieldSelect || !plotEl || !detail) return;

            const DEFAULT_RANGES = {{ x: [-0.1, 1.1], y: [-0.14, 0.94] }};
            const BAND_COLORS = {{
                '0-15': '#e8c9a0',
                '15-60': '#c8956a',
                '60+': '#8b5a2b'
            }};

            function escapeCallout(value) {{
                return String(value === null || value === undefined ? '' : value)
                    .replace(/&/g, '&amp;')
                    .replace(/</g, '&lt;')
                    .replace(/>/g, '&gt;')
                    .replace(/"/g, '&quot;');
            }}

            function bandLabel(key) {{
                if (key === '0-15') return '0–15 cm band';
                if (key === '15-60') return '15–60 cm band';
                return '60+ cm band';
            }}

            function triX(clay, silt) {{
                return silt / 100 + 0.5 * clay / 100;
            }}
            function triY(clay) {{
                return Math.sqrt(3) / 2 * clay / 100;
            }}

            detail.windows.forEach(window => {{
                const option = document.createElement('option');
                option.value = window.key;
                option.textContent = window.label;
                if (window.key === detail.default_window) option.selected = true;
                depthSelect.appendChild(option);
            }});

            const allOption = document.createElement('option');
            allOption.value = '__all__';
            allOption.textContent = 'All fields (average)';
            fieldSelect.appendChild(allOption);
            detail.order.forEach(fieldId => {{
                const option = document.createElement('option');
                option.value = fieldId;
                option.textContent = fieldId;
                fieldSelect.appendChild(option);
            }});

            const callout = document.createElement('div');
            callout.className = 'texture-callout';
            const calloutHost = plotEl.parentElement || plotEl;
            calloutHost.appendChild(callout);
            let pinned = false;

            function current() {{
                const windowKey = depthSelect.value;
                const fieldId = fieldSelect.value;
                const spec = detail.windows.find(w => w.key === windowKey)
                    || detail.windows[0];
                const bucket = fieldId === '__all__'
                    ? detail.all
                    : (detail.fields[fieldId] || {{}});
                return {{
                    windowKey: windowKey,
                    fieldId: fieldId,
                    spec: spec,
                    aggregate: bucket[windowKey] || null
                }};
            }}

            function aggregateHtml(agg, label, spec) {{
                let cap = '';
                if (agg.cap_cm) {{
                    cap = ' · capped at ' + agg.cap_cm + ' cm'
                        + (agg.cap_kind ? ' (' + agg.cap_kind + ')' : '');
                }} else if (agg.capped_fields) {{
                    cap = ' · field caps applied';
                }}
                return '<h5>' + escapeCallout(label) + '</h5>'
                    + '<div>' + escapeCallout(spec.label) + escapeCallout(cap) + '</div>'
                    + '<div class="tc-class">' + escapeCallout(agg.texture_class) + '</div>'
                    + '<div>Clay ' + agg.clay.toFixed(1) + '% · Silt '
                    + agg.silt.toFixed(1) + '% · Sand '
                    + agg.sand.toFixed(1) + '%</div>'
                    + '<div class="tc-meta">' + agg.horizons + ' horizons · '
                    + agg.components + ' components · thickness-weighted</div>';
            }}

            function pointHtml(point) {{
                return '<h5>' + escapeCallout(point.series) + '</h5>'
                    + '<div>' + escapeCallout(point.depth_text) + ' · '
                    + point.thickness.toFixed(1) + ' in total</div>'
                    + '<div class="tc-class">'
                    + escapeCallout(point.texture_class) + '</div>'
                    + '<div>Clay ' + point.clay.toFixed(1) + '% · Silt '
                    + point.silt.toFixed(1) + '% · Sand '
                    + point.sand.toFixed(1) + '%</div>'
                    + '<div class="tc-meta">' + point.layers + ' horizon'
                    + (point.layers === 1 ? '' : 's') + ' · '
                    + bandLabel(point.band) + '</div>';
            }}

            function hideCallout(force) {{
                if (pinned && !force) return;
                callout.style.display = 'none';
            }}

            function showCallout(ev) {{
                const points = (ev && ev.points) || [];
                const hovered = points[0];
                if (!hovered) return;
                const state = current();
                let html = '';
                if (hovered.data.name === 'Texture sample') {{
                    if (!state.aggregate) return;
                    const label = state.fieldId === '__all__'
                        ? 'All fields'
                        : state.fieldId;
                    html = aggregateHtml(state.aggregate, label, state.spec);
                }} else if (hovered.data.name === 'Horizon samples') {{
                    const list = (state.aggregate && state.aggregate.points) || [];
                    const point = list[hovered.pointNumber];
                    if (!point) return;
                    html = pointHtml(point);
                }} else {{
                    return;
                }}

                callout.innerHTML = html;
                callout.style.display = 'block';

                const plotRect = plotEl.getBoundingClientRect();
                const hostRect = calloutHost.getBoundingClientRect();
                const src = ev.event || {{}};
                const clientX = typeof src.clientX === 'number'
                    ? src.clientX
                    : plotRect.left + plotRect.width / 2;
                const clientY = typeof src.clientY === 'number'
                    ? src.clientY
                    : plotRect.top + plotRect.height / 2;
                const cx = clientX - hostRect.left;
                const cy = clientY - hostRect.top;
                const plotLeft = plotRect.left - hostRect.left;
                const plotTop = plotRect.top - hostRect.top;
                const w = callout.offsetWidth;
                const h = callout.offsetHeight;
                const pad = 8;
                const left = Math.max(
                    plotLeft + pad,
                    Math.min(cx - w / 2, plotLeft + plotRect.width - w - pad)
                );
                let top = cy - h - 16;
                let dir = 'below';
                if (top < plotTop + pad) {{
                    top = cy + 18;
                    dir = 'above';
                }}
                top = Math.max(
                    plotTop + pad,
                    Math.min(top, plotTop + plotRect.height - h - pad)
                );
                const tail = Math.max(16, Math.min(cx - left, w - 16));
                callout.style.left = left + 'px';
                callout.style.top = top + 'px';
                callout.style.setProperty('--tail-x', tail + 'px');
                callout.dataset.dir = dir;
            }}

            function updateTextureSample() {{
                const state = current();
                const aggregateIndex = plotEl.data.findIndex(
                    trace => trace.name === 'Texture sample'
                );
                const horizonIndex = plotEl.data.findIndex(
                    trace => trace.name === 'Horizon samples'
                );
                if (aggregateIndex < 0) return;

                const label = state.fieldId === '__all__'
                    ? 'All fields'
                    : state.fieldId;
                const color = state.fieldId === '__all__'
                    ? '#1e3a5f'
                    : (detail.colors[state.fieldId] || '#1e3a5f');
                const aggregate = state.aggregate;
                const visible = !!aggregate;
                const markerX = visible ? [triX(aggregate.clay, aggregate.silt)] : [];
                const markerY = visible ? [triY(aggregate.clay)] : [];

                Plotly.restyle(plotEl, {{
                    x: [markerX],
                    y: [markerY],
                    text: [[label]],
                    visible: [visible],
                    'marker.color': [color]
                }}, [aggregateIndex]);

                const showHorizons = !!(horizonToggle && horizonToggle.checked
                    && aggregate && aggregate.points && aggregate.points.length);
                const xs = [];
                const ys = [];
                const sizes = [];
                const colors = [];
                if (showHorizons) {{
                    aggregate.points.forEach(point => {{
                        xs.push(triX(point.clay, point.silt));
                        ys.push(triY(point.clay));
                        sizes.push(Math.min(38, 9 + 3.1 * Math.sqrt(point.thickness)));
                        colors.push(BAND_COLORS[point.band] || BAND_COLORS['60+']);
                    }});
                }}
                if (horizonIndex >= 0) {{
                    Plotly.restyle(plotEl, {{
                        x: [xs],
                        y: [ys],
                        'marker.size': [sizes],
                        'marker.color': [colors],
                        visible: [showHorizons]
                    }}, [horizonIndex]);
                }}

                pinned = false;
                hideCallout(true);
            }}

            function fitView() {{
                const state = current();
                if (!state.aggregate) return;
                const points = [[state.aggregate.clay, state.aggregate.silt]];
                if (horizonToggle && horizonToggle.checked && state.aggregate.points) {{
                    state.aggregate.points.forEach(point => {{
                        points.push([point.clay, point.silt]);
                    }});
                }}
                const xs = points.map(p => triX(p[0], p[1]));
                const ys = points.map(p => triY(p[0]));
                const minX = Math.min.apply(null, xs);
                const maxX = Math.max.apply(null, xs);
                const minY = Math.min.apply(null, ys);
                const maxY = Math.max.apply(null, ys);
                const span = Math.max(maxX - minX, maxY - minY, 0.12) * 1.5;
                const cx = (minX + maxX) / 2;
                const cy = (minY + maxY) / 2;
                Plotly.relayout(plotEl, {{
                    'xaxis.range': [cx - span / 2, cx + span / 2],
                    'yaxis.range': [cy - span / 2, cy + span / 2]
                }});
            }}

            function resetView() {{
                Plotly.relayout(plotEl, {{
                    'xaxis.range': DEFAULT_RANGES.x,
                    'yaxis.range': DEFAULT_RANGES.y
                }});
            }}

            plotEl.on('plotly_hover', showCallout);
            plotEl.on('plotly_unhover', () => hideCallout(false));
            plotEl.on('plotly_relayout', () => {{
                pinned = false;
                hideCallout(true);
            }});
            plotEl.on('plotly_click', ev => {{
                if (ev && ev.points && ev.points.length) {{
                    pinned = true;
                    showCallout(ev);
                }} else {{
                    pinned = false;
                    hideCallout(true);
                }}
            }});
            window.addEventListener('resize', () => hideCallout(true));

            if (horizonToggle) {{
                horizonToggle.addEventListener('change', updateTextureSample);
            }}
            if (fitBtn) fitBtn.addEventListener('click', fitView);
            if (resetBtn) resetBtn.addEventListener('click', resetView);

            depthSelect.addEventListener('change', updateTextureSample);
            fieldSelect.addEventListener('change', updateTextureSample);
            updateTextureSample();
        }}

        initTextureControls();

        window.addEventListener('resize', () => {{
            ['fig-ndvi', 'fig-climate', 'fig-map', 'fig-soil', 'fig-texture', 'fig-constraints',
             'fig-brief-season', 'fig-brief-drainage-mix', 'fig-brief-drainage-loss'].forEach(id => {{
                const el = document.getElementById(id);
                if (el && el.data) Plotly.Plots.resize(id);
            }});
        }});
    </script>

    {soil_script}
</body>
</html>
"""

    return html


def _dataframe_to_html(df: pd.DataFrame, title: str) -> str:
    """Convert DataFrame to responsive HTML table."""
    if df is None or df.empty:
        return f"<p>No {title.lower()} available</p>"

    # Round numeric columns
    df_display = df.copy()
    for col in df_display.select_dtypes(include=["float64", "float32"]).columns:
        df_display[col] = df_display[col].round(2)

    return df_display.to_html(
        classes="score-table",
        index=False,
        border=0,
        justify="left",
        escape=False,
    )


RISK_TABLE_COLUMNS = {
    "field_id": "Field",
    "risk_score": "Risk score",
    "risk_rank": "Rank",
    "raw_ndvi_mean_gap": "NDVI mean gap",
    "raw_ndvi_peak_gap": "NDVI peak gap",
    "raw_drainage": "Drainage share",
    "raw_erosion": "Erosion score",
    "raw_rotation_diversity_gap": "Rotation gap",
    "ndvi_confidence": "NDVI confidence",
}


def _build_risk_table_html(risk_scores: Optional[pd.DataFrame]) -> str:
    """Trim the Risk Index table to interpretable columns with clear names."""
    if risk_scores is None or risk_scores.empty:
        return "<p>No risk data available</p>"
    columns = [col for col in RISK_TABLE_COLUMNS if col in risk_scores.columns]
    if not columns:
        return _dataframe_to_html(risk_scores, "Field Risk Index")
    df_display = risk_scores[columns].rename(columns=RISK_TABLE_COLUMNS)
    for col in df_display.select_dtypes(include=["float64", "float32"]).columns:
        df_display[col] = df_display[col].round(2)
    return df_display.to_html(
        classes="score-table",
        index=False,
        border=0,
        justify="left",
        escape=False,
    )


def _build_narrative_html(narrative: dict) -> str:
    """Build narrative interpretation blocks as HTML."""
    summary = narrative.get("summary") or "This dashboard summarizes field-level variability in soil, weather, vegetation, and risk."

    html = f"""
    <div class="narrative-section">
        <h3>📘 Dashboard Overview</h3>
        <p>{summary}</p>
    </div>
    """

    # Top risk fields
    if narrative.get("top_risk_fields"):
        html += """
        <div class="narrative-section">
            <h3>⚠️ Top Risk Fields</h3>
            <p>Fields requiring the most attention based on NDVI stress and inherent constraints:</p>
        """
        for field in narrative["top_risk_fields"]:
            html += f"""
            <div class="field-item">
                <strong>{field['field_id']}</strong> (Risk Score: {field['risk_score']}/100)
                <br>
                <small>{field.get('reason', 'High risk')}</small>
            </div>
            """
        html += "</div>"

    # Constraint priorities
    if narrative.get("constraint_opportunities"):
        html += """
        <div class="narrative-section">
            <h3>🧭 Soil Constraint Priorities</h3>
            <p>Fields to investigate first, based on documented SSURGO thresholds:</p>
        """
        for field in narrative["constraint_opportunities"]:
            html += f"""
            <div class="field-item">
                <strong>{field['field_id']}</strong> (sample priority {field.get('priority', '-')},
                {field.get('constraint_count', 0)} constraint(s))
                <br>
                <small>Primary limiting factor: {field.get('primary_factor', 'No data')}
                {field.get('primary_value', '')} ({field.get('primary_status', 'unknown')})</small>
            </div>
            """
        html += "</div>"

    # Soil opportunities
    if narrative.get("soil_opportunities"):
        html += """
        <div class="narrative-section">
            <h3>🌿 Custom Suitability Opportunities</h3>
            <p>Fields where soil improvement may increase productivity (custom SSURGO index):</p>
        """
        for field in narrative["soil_opportunities"]:
            html += f"""
            <div class="field-item">
                <strong>{field['field_id']}</strong> (Suitability: {field['score']}/100)
                <br>
                <small>{field.get('recommendation', 'Consider soil testing')}</small>
            </div>
            """
        html += "</div>"

    # Next actions
    if narrative.get("next_actions"):
        html += """
        <div class="narrative-section">
            <h3>✅ Recommended Next Steps</h3>
            <ul>
        """
        for action in narrative["next_actions"]:
            html += f"<li>{action}</li>"
        html += """
            </ul>
        </div>
        """

    # Caveats
    if narrative.get("caveats"):
        html += """
        <div class="caveat-box" style="background-color: #f0f8ff; border-color: #2c5aa0;">
            <h4 style="color: #2c5aa0; margin-top: 0;">Important Limitations &amp; Disclaimers</h4>
        """
        for caveat in narrative["caveats"]:
            html += f"<p>{caveat}</p>"
        html += "</div>"

    return html


def _esc(value) -> str:
    from html import escape
    return escape("" if value is None else str(value))


BRIEF_ICONS = {
    "droplet": '<path d="M12 3.5c3.6 4.4 6 7.9 6 10.8a6 6 0 0 1-12 0c0-2.9 2.4-6.4 6-10.8z"/>',
    "satellite": (
        '<path d="M4.5 9.5l5-5 3 3-5 5z"/><path d="M11.5 16.5l5-5 3 3-5 5z"/>'
        '<path d="M9.5 9.5l5 5"/><path d="M15 4a5 5 0 0 1 5 5"/><path d="M15 7a2 2 0 0 1 2 2"/>'
    ),
    "flask": (
        '<path d="M9 3h6"/><path d="M10 3v6.5L4.8 18.6A1.6 1.6 0 0 0 6.2 21h11.6'
        'a1.6 1.6 0 0 0 1.4-2.4L14 9.5V3"/><path d="M7.5 15h9"/>'
    ),
    "sprout": (
        '<path d="M12 21v-8"/><path d="M12 13c0-4.4 3-7.5 8-7.5 0 4.4-3 7.5-8 7.5z"/>'
        '<path d="M12 15c0-3.3-2.6-5.5-7-5.5 0 3.3 2.6 5.5 7 5.5z"/>'
    ),
    "alert": (
        '<path d="M12 4l9 16H3z"/><path d="M12 10v4"/><path d="M12 17.2v.1"/>'
    ),
    "leaf": (
        '<path d="M20 4c-9 0-15 4-15 11a5 5 0 0 0 5 5c7 0 10-6 10-16z"/>'
        '<path d="M4 20c2-5 5-8 10-10"/>'
    ),
    "sun": (
        '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2"/>'
        '<path d="M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M19.1 4.9l-1.4 1.4M6.3 17.7l-1.4 1.4"/>'
    ),
    "layers": (
        '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 12l9 5 9-5"/><path d="M3 16l9 5 9-5"/>'
    ),
}


def _icon(name: str, size: int = 20) -> str:
    path = BRIEF_ICONS.get(name, "")
    return (
        f'<svg class="brief-icon" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{path}</svg>'
    )


def _build_field_brief_html(brief: dict) -> str:
    """Grower brief: header, headline, KPI tiles, two evidence charts, actions."""
    warning_html = ""
    if brief.get("warning"):
        warning_html = (
            f'<span class="brief-pill pill-warning">{_icon("alert", 14)} '
            f'{_esc(brief["warning"])}</span>'
        )
    header = f"""
    <div class="brief-top">
        <div>
            <p class="brief-title">{_esc(brief["title"])}</p>
            <p class="brief-subtitle">{_esc(brief["subtitle"])}</p>
        </div>
        {warning_html}
    </div>
    <div class="brief-card">
        <p class="brief-label">What the last five seasons show</p>
        <p class="brief-headline">{_esc(brief["headline"])}</p>
    </div>
    """

    kpi_html = "".join(
        f'<div class="brief-kpi">'
        f'<p class="brief-label">{_esc(k["label"])}</p>'
        f'<p class="kpi-value{" kpi-hero" if k.get("hero") else ""}">{_esc(k["value"])}</p>'
        f'<p class="kpi-sub">{_esc(k.get("sub", ""))}</p></div>'
        for k in brief.get("kpis", [])
    )
    kpis = f'<div class="brief-kpis">{kpi_html}</div>'

    season_html = ""
    if brief.get("season"):
        season_html = f"""
    <div class="brief-card">
        <p class="brief-card-title">Crop canopy and rainfall by season</p>
        <p class="brief-card-sub">{_esc(brief["season"]["caption"])}</p>
        <div id="fig-brief-season" class="figure-container" style="min-height:380px;"></div>
        <p class="brief-note">Line: farm-average canopy (NDVI, a satellite greenness index;
        it tracks canopy, not yield). Shaded band: lowest to highest field. Blue bars: the
        two wettest seasons.</p>
    </div>
    """

    drainage_html = _build_brief_drainage_loss_html(brief)

    rows = _brief_action_rows(brief.get("actions", []))
    actions_html = f"""
    <div class="brief-card">
        <p class="brief-card-title">{_esc(brief["actions_title"])}</p>
        <div class="brief-actions">{rows}</div>
        <p class="brief-sources">{_esc(brief["sources"])}</p>
    </div>
    """

    return (
        '<section class="brief" aria-label="Field brief">'
        + header + kpis + season_html + drainage_html + actions_html
        + "</section>"
    )


def _brief_action_rows(actions: list) -> str:
    """Action rows shared by the brief and trends layouts."""
    return "".join(
        f"""
        <div class="brief-action">
            <span class="brief-action-icon">{_icon(a.get("icon", ""))}</span>
            <div class="brief-action-body">
                <p class="brief-action-title">{_esc(a["title"])}</p>
                <p class="brief-action-why">{_esc(a["why"])}</p>
            </div>
            <span class="brief-pill pill-{_esc(a["priority"].lower())}">{_esc(a["priority"])}</span>
        </div>"""
        for a in actions
    )


def _plant_svg() -> str:
    """Decorative corn/soy illustration for the trends card."""
    return (
        '<svg viewBox="0 0 90 130" aria-hidden="true" focusable="false">'
        '<path d="M45 126V46" stroke="#4f6b2a" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M45 99c-17 0-26-9-26-23 13 0 26 8 26 23z" fill="#7d9147"/>'
        '<path d="M45 84c17 0 26-9 26-23-13 0-26 8-26 23z" fill="#6b7f3a"/>'
        '<path d="M45 66c-14 0-22-8-22-20 11 0 22 7 22 20z" fill="#8ea05a"/>'
        '<path d="M45 50c0-13 3-20 3-30M45 50c0-13-3-20-3-30" stroke="#b7c48a" '
        'stroke-width="2" stroke-linecap="round" fill="none"/>'
        '<circle cx="48" cy="17" r="2.5" fill="#c9b36a"/><circle cx="42" cy="17" r="2.5" fill="#c9b36a"/>'
        "</svg>"
    )


def _build_trends_html(brief: dict) -> str:
    """Grower brief: canopy line, 2x2 KPI tiles, rainfall bars, actions."""
    charts = brief.get("charts") or {}
    card_title = charts.get("card_title", "Trends + KPIs")
    canopy_title = charts.get("canopy_title", "Farm canopy (NDVI) by season")
    bars_title = charts.get("bars_title", "Growing-season rainfall (mm)")
    canopy_note = charts.get("canopy_note")
    bars_note = charts.get("bars_note")
    canopy_note_html = (
        f'<p class="trends-chart-note">{_esc(canopy_note)}</p>' if canopy_note else ""
    )
    bars_note_html = (
        f'<p class="trends-chart-note">{_esc(bars_note)}</p>' if bars_note else ""
    )
    warning_html = ""
    if brief.get("warning"):
        warning_html = (
            f'<span class="brief-pill pill-warning">{_icon("alert", 14)} '
            f'{_esc(brief["warning"])}</span>'
        )

    kpis = "".join(
        f"""
            <div class="trend-tile">
                <span class="trend-icon">{_icon(k.get("icon", "leaf"), 18)}</span>
                <p class="trend-value{' trend-value--text' if k.get("text") else ''}">{k["value"] if k.get("html") else _esc(k["value"])}</p>
                <p class="trend-label">{k["label"] if k.get("html") else _esc(k["label"])}</p>
                <p class="trend-sub">{_esc(k.get("sub", ""))}</p>
            </div>"""
        for k in brief.get("kpis", [])
    )

    return (
        '<section class="trends" aria-label="Trends and KPIs">'
        f"""
        <div class="trends-top">
            <div>
                <p class="trends-title">{_esc(brief["title"])}</p>
                <p class="trends-subtitle">{_esc(brief["subtitle"])}</p>
            </div>
            {warning_html}
        </div>
        <div class="trends-card trends-headline-card">
            <p class="trends-eyebrow">What the last five seasons show</p>
            <p class="trends-headline">{_esc(brief["headline"])}</p>
            {f'<p class="trends-subhead">{_esc(brief["subhead"])}</p>' if brief.get("subhead") else ''}
        </div>
        <div class="trends-card">
            <p class="trends-card-title">{_esc(card_title)}</p>
            <div class="trends-grid">
                <div class="trends-chart">
                    <p class="trends-chart-title">{_esc(canopy_title)}</p>
                    <div id="fig-trends-canopy" class="figure-container" style="min-height:210px;"></div>
                    {canopy_note_html}
                </div>
                <div class="trends-tiles">{kpis}</div>
            </div>
            <div class="trends-bars">
                <div class="trends-chart">
                    <p class="trends-chart-title">{_esc(bars_title)}</p>
                    <div id="fig-trends-rain" class="figure-container" style="min-height:230px;"></div>
                    {bars_note_html}
                </div>
                <div class="trends-plant">{_plant_svg()}</div>
            </div>
        </div>
        <div class="trends-card">
            <p class="trends-card-title">{_esc(brief["actions_title"])}</p>
            <div class="brief-actions">{_brief_action_rows(brief.get("actions", []))}</div>
            <p class="brief-sources">{_esc(brief["sources"])}</p>
        </div>
        """
        "</section>"
    )


def _build_brief_drainage_loss_html(brief: dict) -> str:
    """Evidence card: poorly drained share vs canopy loss in the wettest year."""
    if not brief.get("drainage"):
        return ""
    d = brief["drainage"]
    return f"""
    <div class="brief-card">
        <p class="brief-card-title">{_esc(d["title"])}</p>
        <p class="brief-card-sub">{_esc(d["caption"])}</p>
        <div class="brief-legend">
            <span><i style="background:#f47230;border-radius:50%"></i>Check drainage first</span>
            <span><i style="background:#a3a3a3;border-radius:2px"></i>Other fields</span>
        </div>
        <div id="fig-brief-drainage-loss" class="figure-container" style="min-height:320px;"></div>
    </div>
    """


def _build_brief_drainage_mix_html(brief: dict = None) -> str:
    """Appendix card: area-weighted drainage composition behind the brief."""
    if not brief or not brief.get("drainage"):
        return ""
    return """
    <div class="figure-card">
        <div class="figure-card-header">
            <h3>💧 Drainage mix by field</h3>
        </div>
        <div class="figure-card-body">
            <div id="fig-brief-drainage-mix" class="figure-container" style="min-height:360px;"></div>
            <small class="text-muted">
                Area-weighted from USDA SSURGO map units and components; most poorly drained
                field at top. The brief's "poorly drained share" is the two blue classes
                (poorly + very poorly drained).
            </small>
        </div>
    </div>
    """


def _build_methods_html(narrative: dict) -> str:
    """Methods and limitations for the brief appendix."""
    items = [
        "Poorly drained share: area-weighted share of poorly + very poorly drained SSURGO "
        "components. 'Fields mostly wet soil' counts fields whose dominant class is poorly "
        "or very poorly drained.",
        "Canopy loss: change in each field's seasonal mean NDVI from the year before the "
        "wettest season to the wettest season. Fields to walk first are drainage-limited "
        "and in the top quarter of that loss, shown only when the correlation is r ≥ 0.5.",
        "Season share: two-way sum-of-squares split of the field × season NDVI table into "
        "between-season and between-field variation.",
        "Heat days: days with maximum air temperature above 32 °C in the growing season "
        "(NASA POWER, farm-level).",
        "Fertility check: organic matter, available water, CEC, and pH compared with the "
        "documented thresholds in the SSURGO Soil Constraints card. Values are survey "
        "estimates, not lab tests.",
        "Actions are generated by fixed rules from these flags; the custom suitability "
        "index and the Field Risk Index are not used in the brief.",
    ]
    items += list((narrative or {}).get("caveats", []))
    lis = "".join(f"<li>{_esc(item)}</li>" for item in items)
    return f"""
    <div class="narrative-section">
        <h3>Methods &amp; limitations</h3>
        <ul class="methods-list">{lis}</ul>
    </div>
    """
