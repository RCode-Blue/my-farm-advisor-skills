"""
Regions module: season windows, GDD units, hemisphere mapping, metadata-driven labels.

No hardcoded grower, farm, state, crop, or year. Everything driven by metadata.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class RegionConfig:
    """Region-aware configuration derived from farm metadata."""

    country: str  # 'US' or 'AU' etc.
    state_abbr: str  # e.g. 'IA', 'IL', 'QLD'
    crop: str  # e.g. 'corn', 'soybean'
    hemisphere: str  # 'Northern' or 'Southern'
    gdd_unit: str  # '°F' or '°C'
    season_start_month: int  # 1-12
    season_end_month: int  # 1-12
    soil_source: str  # e.g. 'usda-sda', 'slga'
    region_label: str  # human-readable region descriptor


def get_region(farm_metadata: dict, field_metadata: Optional[dict] = None) -> RegionConfig:
    """
    Derive region config from farm and field metadata.

    Args:
        farm_metadata: farm.json dict with country, state, crop
        field_metadata: optional field metadata

    Returns:
        RegionConfig with season windows, units, labels

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Region derivation not yet implemented")
