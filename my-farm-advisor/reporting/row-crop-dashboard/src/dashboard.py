#!/usr/bin/env python3
"""
Flask dashboard app: web interface and API for Row Crop Intelligence Dashboard.

Provides:
- GET /dashboard/<grower> → interactive HTML dashboard
- GET /api/dashboard/<grower> → JSON with figures and scores
- GET /api/growers → list available growers
- GET /admin → admin panel for grower/region/year selection
- POST /api/export → export dashboard as static HTML
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional

import pandas as pd
from flask import Flask, render_template, request, jsonify, send_file, url_for
from werkzeug.exceptions import BadRequest, NotFound

from data_loader import (
    GrowerContext,
    load_grower_context,
    load_soil,
    load_weather,
    load_ndvi,
    load_rotation,
    load_field_boundaries,
    load_soil_texture,
    load_soil_horizons,
    load_soil_restrictions,
    load_soil_types,
    load_drainage_profiles,
    apply_drainage_profiles,
)
from regions import get_region
from scores import compute_suitability_index, compute_risk_index
from constraints import compute_soil_constraints
from figures import (
    fig_ndvi_variability,
    fig_climate_context,
    fig_field_map,
    fig_soil_comparison,
    fig_texture_triangle,
    fig_constraint_heatmap,
    fig_trends_canopy,
    fig_trends_rain,
    fig_brief_drainage_loss,
    fig_brief_drainage_mix,
    _ndvi_year_matrix,
)
from brief import build_field_brief
from template import render_html
from export import export_dashboard_html
from narrative import build_narrative

logger = logging.getLogger(__name__)

# Configure Flask
app = Flask(__name__, template_folder="../templates")
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600  # 1 hour cache

# Global cache for grower contexts (prevent reload on every request)
_grower_cache = {}

def get_data_root() -> Path:
    """Get DATA_PIPELINE_DATA_ROOT from environment."""
    root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
    if not root:
        raise RuntimeError(
            "DATA_PIPELINE_DATA_ROOT environment variable not set. "
            "Set it before starting the Flask app."
        )
    return Path(root) / "data-pipeline"


def load_grower_dashboard_data(grower_slug: str) -> dict:
    """
    Load all dashboard data for a grower: context, soil, weather, NDVI, figures, scores.

    Args:
        grower_slug: grower identifier

    Returns:
        dict with 'context', 'figures', 'scores', 'narrative'

    Raises:
        NotFound: if grower does not exist
        RuntimeError: if data loading fails
    """
    # Check cache
    if grower_slug in _grower_cache:
        return _grower_cache[grower_slug]

    data_root = get_data_root()

    # Load grower context
    ctx = load_grower_context(grower_slug, data_root)
    if ctx is None:
        raise NotFound(f"Grower '{grower_slug}' not found")

    # Load all data sources
    soil_data = load_soil(ctx)
    weather_data = load_weather(ctx)
    ndvi_data = load_ndvi(ctx)
    rotation_data = load_rotation(ctx)
    boundaries = load_field_boundaries(ctx)
    texture_data = load_soil_texture(ctx)
    soil_horizons = load_soil_horizons(ctx)
    soil_restrictions = load_soil_restrictions(ctx)
    soil_types = load_soil_types(ctx)
    drainage_profiles = load_drainage_profiles(ctx, soil_horizons, soil_types)
    soil_data = apply_drainage_profiles(soil_data, drainage_profiles)
    region = get_region(ctx.farm_metadata)

    # Compute NDVI matrix (optional, for heatmap optimization)
    ndvi_matrix = _ndvi_year_matrix(ctx, ndvi_data)

    # Compute scores first: map and soil figures need them.
    suitability_scores = compute_suitability_index(ctx.fields, soil_data, rotation_data)
    risk_scores = compute_risk_index(
        ctx.fields, weather_data, ndvi_data, soil_data, rotation_data
    )
    soil_constraints = compute_soil_constraints(ctx.fields, soil_data)

    # Build the brief before the figures so the map can default to the story
    # variable the headline and actions are about.
    field_brief = build_field_brief(
        ctx, soil_constraints, drainage_profiles, ndvi_matrix, rotation_data,
        weather_data, suitability_scores,
    )
    if field_brief is None:
        logger.warning(f"Field brief unavailable for {grower_slug}; using standard layout")

    # Build figures
    figures_dict = {
        "ndvi": fig_ndvi_variability(ctx.fields, ndvi_data, ndvi_matrix, region),
        "climate": fig_climate_context(ctx.fields, weather_data, region),
        "climate_heat": fig_climate_heat_days(ctx.fields, weather_data, region),
        "field_map": fig_field_map(
            ctx.fields, boundaries, suitability_scores, risk_scores, region,
            constraints=soil_constraints,
            drainage_profiles=drainage_profiles,
            story=(field_brief or {}).get("story"),
        ),
        "soil": fig_soil_comparison(
            ctx.fields, suitability_scores
        ),
        "texture": fig_texture_triangle(
            suitability_scores, texture_data, soil_horizons, soil_restrictions
        ),
        "constraints": fig_constraint_heatmap(soil_constraints),
    }

    # Add the brief card figures.
    if field_brief is not None:
        figures_dict["trends_canopy"] = fig_trends_canopy(field_brief)
        figures_dict["trends_rain"] = fig_trends_rain(field_brief)
        figures_dict["brief_drainage_mix"] = fig_brief_drainage_mix(field_brief)
        if field_brief.get("drainage"):
            figures_dict["brief_drainage_loss"] = fig_brief_drainage_loss(field_brief)

    # Build narrative (interpretation blocks)
    narrative = build_narrative(
        ctx, suitability_scores, risk_scores, soil_constraints, ndvi_data, weather_data
    )

    # Cache result
    result = {
        "context": ctx,
        "figures": figures_dict,
        "soil_health_scores": suitability_scores,
        "risk_scores": risk_scores,
        "narrative": narrative,
        "soil_horizons": soil_horizons,
        "soil_restrictions": soil_restrictions,
        "soil_types": soil_types,
        "soil_summary": soil_data,
        "soil_constraints": soil_constraints,
        "field_brief": field_brief,
    }
    _grower_cache[grower_slug] = result
    
    return result


@app.route("/")
def index():
    """Root page: redirect to admin."""
    return jsonify({"message": "Row Crop Intelligence Dashboard API", "endpoints": {
        "admin": url_for("admin_panel"),
        "api_growers": url_for("api_growers"),
        "api_dashboard": url_for("api_dashboard", grower="<grower-slug>"),
        "dashboard": url_for("dashboard", grower="<grower-slug>"),
    }})


@app.route("/admin")
def admin_panel():
    """Admin panel: select grower, region, year; rebuild & download."""
    data_root = get_data_root()
    
    # List available growers
    growers_dir = data_root / "growers"
    growers = []
    if growers_dir.exists():
        for grower_path in growers_dir.iterdir():
            if grower_path.is_dir():
                grower_json = grower_path / "grower.json"
                if grower_json.exists():
                    with open(grower_json) as f:
                        grower_data = json.load(f)
                        growers.append({
                            "slug": grower_path.name,
                            "name": grower_data.get("name", grower_path.name),
                            "region": grower_data.get("region", "Unknown"),
                        })
    
    return render_template("admin.html", growers=growers)


@app.route("/api/growers")
def api_growers():
    """List available growers."""
    data_root = get_data_root()
    
    growers = []
    growers_dir = data_root / "growers"
    if growers_dir.exists():
        for grower_path in growers_dir.iterdir():
            if grower_path.is_dir():
                grower_json = grower_path / "grower.json"
                if grower_json.exists():
                    with open(grower_json) as f:
                        grower_data = json.load(f)
                        growers.append({
                            "slug": grower_path.name,
                            "name": grower_data.get("name"),
                            "region": grower_data.get("region"),
                            "farms": len(list((grower_path / "farms").iterdir())) if (grower_path / "farms").exists() else 0,
                        })
    
    return jsonify({"growers": growers})


@app.route("/dashboard/<grower>")
def dashboard(grower: str):
    """Interactive HTML dashboard for a grower."""
    try:
        data = load_grower_dashboard_data(grower)
        
        # Render HTML dashboard
        html_content = render_html(
            ctx=data["context"],
            figures=data["figures"],
            soil_health_scores=data["soil_health_scores"],
            risk_scores=data["risk_scores"],
            narrative=data["narrative"],
            soil_horizons=data["soil_horizons"],
            soil_restrictions=data["soil_restrictions"],
            soil_types=data["soil_types"],
            soil_summary=data["soil_summary"],
            soil_constraints=data["soil_constraints"],
            field_brief=data["field_brief"],
            brief_style="trends",
        )
        
        return html_content, 200, {"Content-Type": "text/html; charset=utf-8"}
    except NotFound as e:
        return render_template("error.html", error=str(e)), 404
    except Exception as e:
        logger.exception(f"Error loading dashboard for {grower}")
        return render_template("error.html", error=f"Internal error: {str(e)}"), 500


@app.route("/api/dashboard/<grower>")
def api_dashboard(grower: str):
    """JSON API endpoint: return figures and scores as JSON."""
    try:
        data = load_grower_dashboard_data(grower)
        
        # Convert figures to JSON (Plotly's to_json() method)
        figures_json = {}
        for name, fig in data["figures"].items():
            if fig:
                figures_json[name] = json.loads(fig.to_json())
            else:
                figures_json[name] = None
        
        # Convert DataFrames to JSON
        soil_health_json = data["soil_health_scores"].to_dict(orient="records") if data["soil_health_scores"] is not None else []
        risk_json = data["risk_scores"].to_dict(orient="records") if data["risk_scores"] is not None else []
        
        return jsonify({
            "grower_slug": grower,
            "grower_name": (
                data["context"].farm_metadata.get("display_name")
                or grower.replace("-", " ").title()
            ),
            "region": (
                data["context"].farm_metadata.get("region")
                or data["context"].farm_metadata.get("state")
            ),
            "figures": figures_json,
            "soil_health_scores": soil_health_json,
            "risk_scores": risk_json,
            "narrative": data["narrative"],
        })
    except NotFound as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.exception(f"Error loading API dashboard for {grower}")
        return jsonify({"error": f"Internal error: {str(e)}"}), 500


@app.route("/api/export", methods=["POST"])
def api_export():
    """Export dashboard as static HTML file."""
    try:
        payload = request.get_json() or {}
        grower = payload.get("grower")
        
        if not grower:
            raise BadRequest("Missing 'grower' in request body")
        
        data = load_grower_dashboard_data(grower)
        
        # Export to static HTML
        output_path = export_dashboard_html(
            ctx=data["context"],
            figures=data["figures"],
            soil_health_scores=data["soil_health_scores"],
            risk_scores=data["risk_scores"],
            narrative=data["narrative"],
            soil_horizons=data["soil_horizons"],
            soil_restrictions=data["soil_restrictions"],
            soil_types=data["soil_types"],
            soil_summary=data["soil_summary"],
            soil_constraints=data["soil_constraints"],
            field_brief=data["field_brief"],
            brief_style="trends",
            output_dir=Path("/tmp/opencode/exports"),
        )
        
        return jsonify({
            "success": True,
            "file_path": str(output_path),
            "file_size_mb": output_path.stat().st_size / (1024 * 1024),
            "download_url": url_for("download_export", filename=output_path.name),
        })
    except BadRequest as e:
        return jsonify({"error": str(e)}), 400
    except NotFound as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.exception("Error exporting dashboard")
        return jsonify({"error": f"Internal error: {str(e)}"}), 500


@app.route("/download/<filename>")
def download_export(filename: str):
    """Download exported dashboard HTML file."""
    export_dir = Path("/tmp/opencode/exports")
    file_path = export_dir / filename
    
    if not file_path.exists() or not file_path.is_file():
        raise NotFound("Export file not found")
    
    return send_file(file_path, as_attachment=True, mimetype="text/html")


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", error="Page not found"), 404


@app.errorhandler(500)
def internal_error(error):
    return render_template("error.html", error="Internal server error"), 500


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app.run(debug=True, host="0.0.0.0", port=5000)
