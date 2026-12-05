"""
HTML template: render self-contained offline dashboard with GeoJSON inline.

Composed narrative, embedded Plotly figures, score breakdowns, interpretation.
Target < ~15 MB.
"""

from pathlib import Path
from typing import Optional


def render(
    ctx,
    figures: dict,
    soil_health_scores: dict,
    risk_scores: dict,
    narrative: dict,
    out_path: Path,
) -> Path:
    """
    Render self-contained HTML dashboard.

    Args:
        ctx: GrowerContext
        figures: dict of Plotly Figure objects keyed by name
        soil_health_scores: DataFrame of scores + components
        risk_scores: DataFrame of scores + components
        narrative: dict with interpretation blocks
        out_path: destination HTML file

    Returns:
        Path to output HTML

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("HTML rendering not yet implemented")
