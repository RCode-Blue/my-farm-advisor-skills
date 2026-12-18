#!/usr/bin/env python3
"""
Build Row Crop Intelligence Dashboard for a grower.

CLI entry point. Orchestrates data loading, scoring, and dashboard HTML generation.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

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
from scores import compute_suitability_index, compute_risk_index
from constraints import compute_soil_constraints
from figures import (
    fig_ndvi_variability,
    fig_climate_context,
    fig_climate_heat_days,
    fig_field_map,
    fig_soil_comparison,
    fig_texture_triangle,
    fig_constraint_heatmap,
    fig_brief_season,
    fig_brief_drainage_mix,
    fig_brief_drainage_loss,
    fig_trends_canopy,
    fig_trends_rain,
    fig_ia_drainage_share,
    fig_ia_rainfall_trend,
    fig_ia_peak_canopy_2024,
    fig_il_field_water_risk,
    fig_ne_canopy_stability,
    fig_ne_crop_lag,
    _ndvi_year_matrix,
)
from brief import build_field_brief
from template import render_html
from export import export_dashboard_html

logger = logging.getLogger(__name__)


def build_dashboard(
    grower_slug: str,
    data_root: Path,
    output_path: Path = None,
    layout: str = "trends",
    canopy_variant: str = "rainfall",
) -> Path:
    """
    Build and export dashboard HTML for a grower.

    Args:
        grower_slug: grower identifier
        data_root: data-pipeline root directory
        output_path: destination HTML file (optional)
        layout: "trends" (default grower brief with the Trends + KPIs card),
            "brief" (previous brief variant), or "standard" (detail-first
            analyst view); the grower layouts put the existing sections in a
            collapsible appendix
        canopy_variant: Iowa prototype switch for the secondary chart;
            "rainfall" (default, IL/NE unaffected) or "peak2024"

    Returns:
        Path to output HTML file

    Raises:
        RuntimeError: if grower not found or data loading fails
    """
    logger.info(f"Building dashboard for {grower_slug}...")

    # Load grower context
    ctx = load_grower_context(grower_slug, data_root)
    if ctx is None:
        raise RuntimeError(f"Grower '{grower_slug}' not found in {data_root}")

    display_name = (
        ctx.farm_metadata.get("display_name")
        or ctx.grower_slug.replace("-", " ").title()
    )
    region = get_region(ctx.farm_metadata)
    logger.info(f"  → Grower: {display_name}")
    logger.info(f"  → Region: {getattr(region, 'region_label', 'Unknown')}")
    logger.info(f"  → Fields: {len(ctx.fields)}")

    # Load all data sources
    logger.info("Loading soil data...")
    soil_data = load_soil(ctx)

    logger.info("Loading SSURGO soil detail...")
    soil_horizons = load_soil_horizons(ctx)
    soil_restrictions = load_soil_restrictions(ctx)
    soil_types = load_soil_types(ctx)

    logger.info("Computing area-weighted drainage profiles...")
    drainage_profiles = load_drainage_profiles(ctx, soil_horizons, soil_types)
    soil_data = apply_drainage_profiles(soil_data, drainage_profiles)

    logger.info("Loading weather data...")
    weather_data = load_weather(ctx)

    logger.info("Loading NDVI data...")
    ndvi_data = load_ndvi(ctx)

    logger.info("Loading rotation data...")
    rotation_data = load_rotation(ctx)

    logger.info("Loading field boundaries...")
    boundaries = load_field_boundaries(ctx)

    logger.info("Loading soil texture...")
    texture_data = load_soil_texture(ctx)

    # Compute NDVI matrix (optional, for heatmap optimization)
    logger.info("Building NDVI matrix...")
    ndvi_matrix = _ndvi_year_matrix(ctx, ndvi_data)

    # Compute scores first: map and soil figures need them.
    logger.info("Computing suitability index...")
    suitability_scores = compute_suitability_index(ctx.fields, soil_data, rotation_data)

    logger.info("Computing risk index...")
    risk_scores = compute_risk_index(
        ctx.fields, weather_data, ndvi_data, soil_data, rotation_data
    )

    logger.info("Computing SSURGO soil constraints...")
    soil_constraints = compute_soil_constraints(ctx.fields, soil_data)

    # Build the brief before the figures so the map can default to the story
    # variable the headline and actions are about.
    field_brief = None
    farm_story = None
    effective_variant = canopy_variant
    if layout in ("brief", "trends"):
        logger.info("Building field brief...")
        from farm_stories import get_farm_story
        # Get farm story first to pass to brief builder (reads rasters once).
        farm_story = get_farm_story(
            ctx.grower_slug, ctx, soil_constraints, drainage_profiles, ndvi_data, weather_data
        )
        # Fall back to rainfall when peak-canopy evidence is unavailable.
        if (
            canopy_variant == "peak2024"
            and farm_story
            and farm_story.get("story_type") == "ia_drainage"
            and not any(
                row.get("crop_2024") == "corn" and row.get("peak_ndvi_2024") is not None
                for row in farm_story.get("fields", [])
            )
        ):
            effective_variant = "rainfall"
        field_brief = build_field_brief(
            ctx, soil_constraints, drainage_profiles, ndvi_matrix,
            rotation_data, weather_data, suitability_scores,
            ndvi_data=ndvi_data,
            farm_story=farm_story,
            canopy_variant=effective_variant,
        )
        if field_brief is None:
            logger.warning("Field brief unavailable; falling back to standard layout")

    # Build figures
    logger.info("Building figures...")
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
        ) if (farm_story or {}).get("story_type") != "ne_canopy_stability" else None,
        "texture": fig_texture_triangle(
            suitability_scores, texture_data, soil_horizons, soil_restrictions
        ),
        "constraints": fig_constraint_heatmap(soil_constraints),
    }

    if field_brief is not None:
        if layout == "trends":
            story_type = (farm_story or {}).get("story_type")
            if story_type == "ia_drainage":
                # Main visual: drainage constraint by field.
                figures_dict["trends_canopy"] = fig_ia_drainage_share(farm_story)
                # Secondary: prototype variant (rainfall or 2024 peak canopy).
                if effective_variant == "peak2024":
                    figures_dict["trends_rain"] = fig_ia_peak_canopy_2024(farm_story)
                else:
                    figures_dict["trends_rain"] = fig_ia_rainfall_trend(farm_story)
            else:
                if story_type == "ne_canopy_stability":
                    # Main visual: multi-year canopy stability, drought highlighted.
                    # Secondary: drought-year corn vs soybean timing.
                    figures_dict["trends_canopy"] = fig_ne_canopy_stability(farm_story)
                    figures_dict["trends_rain"] = fig_ne_crop_lag(farm_story)
                else:
                    # Always show canopy trend for IL (season data is present).
                    figures_dict["trends_canopy"] = fig_trends_canopy(field_brief)
                    if story_type == "il_water_management":
                        figures_dict["trends_rain"] = fig_il_field_water_risk(farm_story)
                    else:
                        figures_dict["trends_rain"] = fig_trends_rain(field_brief)

            if field_brief.get("drainage"):
                figures_dict["brief_drainage_loss"] = fig_brief_drainage_loss(field_brief)
            figures_dict["brief_drainage_mix"] = fig_brief_drainage_mix(field_brief)
        else:
            figures_dict["brief_season"] = fig_brief_season(field_brief)
            figures_dict["brief_drainage_mix"] = fig_brief_drainage_mix(field_brief)
            if field_brief.get("drainage"):
                figures_dict["brief_drainage_loss"] = fig_brief_drainage_loss(field_brief)

    # Build narrative
    from narrative import build_narrative
    logger.info("Building narrative...")
    narrative = build_narrative(
        ctx, suitability_scores, risk_scores, soil_constraints, ndvi_data, weather_data
    )

    # Determine output path
    if output_path is None:
        output_path = (
            ctx.data_root
            / "growers"
            / ctx.grower_slug
            / "farms"
            / ctx.farm_slug
            / "derived"
            / "dashboards"
            / "row-crop-dashboard.html"
        )

    # Export
    logger.info(f"Exporting dashboard to {output_path}...")
    output_file = export_dashboard_html(
        ctx=ctx,
        figures=figures_dict,
        soil_health_scores=suitability_scores,
        risk_scores=risk_scores,
        narrative=narrative,
        soil_horizons=soil_horizons,
        soil_restrictions=soil_restrictions,
        soil_types=soil_types,
        soil_summary=soil_data,
        drainage_profiles=drainage_profiles,
        soil_constraints=soil_constraints,
        field_brief=field_brief,
        brief_style=layout,
        output_dir=output_path.parent,
    )

    logger.info(f"✓ Dashboard built successfully: {output_file}")
    return output_file


def main():
    parser = argparse.ArgumentParser(
        description="Build Row Crop Intelligence Dashboard for a grower",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  %(prog)s --grower ia-grower
  %(prog)s --grower il-grower --data-root /data/my-farm-advisor-runtime/data-pipeline
  %(prog)s --grower ne-grower --out /tmp/dashboards/ne-dashboard.html
        """,
    )
    parser.add_argument(
        "--grower",
        required=True,
        metavar="SLUG",
        help="Grower slug (required)",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        metavar="PATH",
        help="Data root (defaults to DATA_PIPELINE_DATA_ROOT env var or error)",
    )
    parser.add_argument(
        "--out",
        default=None,
        metavar="PATH",
        help="Output HTML path (defaults to derived/dashboards/row-crop-dashboard.html)",
    )
    parser.add_argument(
        "--layout",
        choices=["trends", "brief", "standard"],
        default="trends",
        help="Page layout: 'trends' (default grower brief), 'brief' "
             "(previous brief variant), or 'standard' (detail-first view)",
    )
    parser.add_argument(
        "--canopy-variant",
        choices=["rainfall", "peak2024"],
        default="rainfall",
        help="Iowa prototype switch for the secondary chart: 'rainfall' "
             "(default) or 'peak2024'. Ignored for other growers.",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )

    args = parser.parse_args()

    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(levelname)s: %(message)s",
    )

    # Get data root
    if not args.data_root:
        args.data_root = os.environ.get("DATA_PIPELINE_DATA_ROOT")
        if not args.data_root:
            parser.error(
                "No --data-root provided and DATA_PIPELINE_DATA_ROOT not set"
            )

    data_root = Path(args.data_root) / "data-pipeline"
    if not data_root.exists():
        parser.error(f"Data root does not exist: {data_root}")

    output_path = Path(args.out) if args.out else None

    try:
        output_file = build_dashboard(
            args.grower, data_root, output_path,
            layout=args.layout, canopy_variant=args.canopy_variant,
        )
        print(f"\n✓ Success! Dashboard exported to:\n  {output_file}")
        sys.exit(0)
    except Exception as e:
        logger.error(f"✗ Failed to build dashboard: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
