"""
Export dashboard as static HTML file.

Builds fully self-contained, shareable HTML reports with all data inline.
No external dependencies or network calls required at viewing time.
"""

import logging
import shutil
from pathlib import Path
from typing import Optional

import pandas as pd

from template import render_html

logger = logging.getLogger(__name__)


def export_dashboard_html(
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
    brief_style: str = "brief",
    output_dir: Path = None,
) -> Path:
    """
    Export dashboard as a self-contained static HTML file.

    Args:
        ctx: GrowerContext
        figures: dict of Plotly Figure objects
        soil_health_scores: DataFrame of scores
        risk_scores: DataFrame of scores
        narrative: dict with interpretation
        soil_horizons: optional SSURGO horizon DataFrame
        soil_restrictions: optional SSURGO restriction DataFrame
        soil_types: optional per-field soil-type GeoJSON
        soil_summary: optional farm-level SSURGO summary dict
        drainage_profiles: optional area-weighted drainage composition per field
        soil_constraints: optional transparent SSURGO constraint profile
        field_brief: optional grower brief (enables the brief layout)
        brief_style: "brief" or "trends" rendering of the brief
        output_dir: destination directory (defaults to data-pipeline grower derived/dashboards)

    Returns:
        Path to output HTML file

    Raises:
        RuntimeError: if output directory cannot be created or written
    """
    # Determine output directory
    if output_dir is None:
        output_dir = (
            ctx.data_root
            / "growers"
            / ctx.grower_slug
            / "farms"
            / ctx.farm_slug
            / "derived"
            / "dashboards"
        )
    
    output_dir.mkdir(parents=True, exist_ok=True)

    # Generate filename with grower slug and timestamp
    from datetime import datetime
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"row-crop-dashboard_{ctx.grower_slug}_{timestamp}.html"
    output_path = output_dir / filename

    # Render HTML
    html_content = render_html(
        ctx=ctx,
        figures=figures,
        soil_health_scores=soil_health_scores,
        risk_scores=risk_scores,
        narrative=narrative,
        soil_horizons=soil_horizons,
        soil_restrictions=soil_restrictions,
        soil_types=soil_types,
        soil_summary=soil_summary,
        drainage_profiles=drainage_profiles,
        soil_constraints=soil_constraints,
        field_brief=field_brief,
        brief_style=brief_style,
    )

    # Write to file
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)
        logger.info(f"Exported dashboard to {output_path}")
        logger.info(f"File size: {output_path.stat().st_size / (1024 * 1024):.2f} MB")
        return output_path
    except IOError as e:
        logger.error(f"Failed to write dashboard HTML: {e}")
        raise RuntimeError(f"Cannot write to {output_path}: {e}")


def cleanup_old_exports(output_dir: Path, keep_days: int = 7) -> int:
    """
    Clean up old exported dashboards, keeping only the most recent N days.

    Args:
        output_dir: directory containing exported dashboards
        keep_days: number of days to keep (older exports are deleted)

    Returns:
        Number of files deleted
    """
    from datetime import datetime, timedelta

    if not output_dir.exists():
        return 0

    cutoff_time = datetime.now() - timedelta(days=keep_days)
    deleted_count = 0

    for file_path in output_dir.glob("row-crop-dashboard_*.html"):
        if file_path.stat().st_mtime < cutoff_time.timestamp():
            try:
                file_path.unlink()
                deleted_count += 1
                logger.info(f"Deleted old export: {file_path.name}")
            except Exception as e:
                logger.warning(f"Failed to delete {file_path.name}: {e}")

    return deleted_count


def bulk_export_growers(
    data_root: Path,
    grower_slugs: list,
    output_base_dir: Path,
    skip_errors: bool = True,
) -> dict:
    """
    Batch export dashboards for multiple growers.

    Args:
        data_root: data-pipeline root
        grower_slugs: list of grower identifiers
        output_base_dir: destination base directory
        skip_errors: continue on export errors if True

    Returns:
        dict with 'success': [slugs], 'failed': [(slug, error_message)]
    """
    from data_loader import (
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
    from scores import compute_soil_health, compute_risk_index
    from constraints import compute_soil_constraints
    from figures import (
        fig_ndvi_variability,
        fig_climate_context,
        fig_field_map,
        fig_soil_comparison,
        fig_texture_triangle,
        fig_constraint_heatmap,
        _ndvi_year_matrix,
    )

    result = {"success": [], "failed": []}

    for grower_slug in grower_slugs:
        try:
            logger.info(f"Exporting dashboard for {grower_slug}...")

            # Load context
            ctx = load_grower_context(grower_slug, data_root)
            if ctx is None:
                raise ValueError(f"Grower '{grower_slug}' not found")

            # Load all data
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

            # Compute scores first: map and soil figures need them.
            soil_health_scores = compute_soil_health(ctx.fields, soil_data)
            risk_scores = compute_risk_index(
                ctx.fields, weather_data, ndvi_data, soil_data, rotation_data
            )
            soil_constraints = compute_soil_constraints(ctx.fields, soil_data)

            # Build figures
            ndvi_matrix = _ndvi_year_matrix(ctx, ndvi_data)
            figures_dict = {
                "ndvi": fig_ndvi_variability(ctx.fields, ndvi_data, ndvi_matrix, region),
                "climate": fig_climate_context(ctx.fields, weather_data, region),
                "field_map": fig_field_map(
                    ctx.fields, boundaries, soil_health_scores, risk_scores, region
                ),
                "soil": fig_soil_comparison(
                    ctx.fields, soil_health_scores
                ),
                "texture": fig_texture_triangle(
                    soil_health_scores, texture_data, soil_horizons,
                    soil_restrictions
                ),
                "constraints": fig_constraint_heatmap(soil_constraints),
            }

            # Build narrative
            from narrative import build_narrative
            narrative = build_narrative(
                ctx, soil_health_scores, risk_scores, soil_constraints
            )

            # Export
            output_path = export_dashboard_html(
                ctx=ctx,
                figures=figures_dict,
                soil_health_scores=soil_health_scores,
                risk_scores=risk_scores,
                narrative=narrative,
                soil_horizons=soil_horizons,
                soil_restrictions=soil_restrictions,
                soil_types=soil_types,
                soil_summary=soil_data,
                drainage_profiles=drainage_profiles,
                soil_constraints=soil_constraints,
                output_dir=output_base_dir / grower_slug,
            )

            result["success"].append(grower_slug)
            logger.info(f"✓ Exported {grower_slug}: {output_path.name}")

        except Exception as e:
            logger.error(f"✗ Failed to export {grower_slug}: {e}")
            result["failed"].append((grower_slug, str(e)))
            if not skip_errors:
                raise

    return result
