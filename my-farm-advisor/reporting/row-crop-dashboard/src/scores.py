"""
Scoring: two relative, within-grower scores with component breakdowns.

No cross-grower comparison. No absolutes.
"""

from dataclasses import dataclass
from typing import Optional
import pandas as pd


@dataclass
class FieldScore:
    """Score and components for one field."""

    field_id: str
    score: float  # 0-100
    rank: int  # 1 = best
    components: dict  # breakdown by input


def compute_soil_health(fields: list, soil_data: dict) -> Optional[pd.DataFrame]:
    """
    Soil Health Score (higher = better).

    Inputs: OM, CEC, AWC, drainage, pH, erosion.
    Within-grower normalization only.

    Returns:
        DataFrame with field_id, score, rank, and component columns
        None if soil data missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Soil health scoring not yet implemented")


def compute_risk_index(
    fields: list, weather_data: dict, ndvi_data: dict, soil_data: dict
) -> Optional[pd.DataFrame]:
    """
    Field Risk Index (higher = more attention needed).

    Inputs: NDVI anomaly, weather stress, poor drainage, erosion, rotation irregularity.
    Within-grower normalization only.
    Framing: next-season (2027) decision support.

    Returns:
        DataFrame with field_id, score, rank, and component columns
        None if critical data missing

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Risk index scoring not yet implemented")
