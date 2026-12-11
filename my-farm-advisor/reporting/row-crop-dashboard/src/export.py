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
    brief_style: str = "trends",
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
        field_brief: optional grower brief (enables the grower layout)
        brief_style: grower layout style: "trends" (default) or "brief"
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
    layout: str = "trends",
) -> dict:
    """
    Batch export dashboards for multiple growers.

    Delegates to build_dashboard so every report uses the same layout and
    content pipeline as a single-grower build.

    Args:
        data_root: data-pipeline root
        grower_slugs: list of grower identifiers
        output_base_dir: destination base directory
        skip_errors: continue on errors if True
        layout: page layout passed to build_dashboard ("trends" by default)

    Returns:
        dict with 'success': [slugs], 'failed': [(slug, error_message)]
    """
    # Local import avoids a circular import: build_dashboard imports
    # export_dashboard_html from this module.
    from build_dashboard import build_dashboard

    result = {"success": [], "failed": []}

    for grower_slug in grower_slugs:
        try:
            logger.info(f"Exporting dashboard for {grower_slug}...")
            output_path = build_dashboard(
                grower_slug,
                data_root,
                output_base_dir / grower_slug / "dashboard.html",
                layout=layout,
            )
            result["success"].append(grower_slug)
            logger.info(f"✓ Exported {grower_slug}: {output_path.name}")
        except Exception as e:
            logger.error(f"✗ Failed to export {grower_slug}: {e}")
            result["failed"].append((grower_slug, str(e)))
            if not skip_errors:
                raise

    return result
