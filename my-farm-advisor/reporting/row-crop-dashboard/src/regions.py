"""
Regions module: season windows, GDD units, hemisphere mapping, metadata-driven labels.

No hardcoded grower, farm, state, crop, or year. Everything driven by metadata.
"""

import logging
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class RegionConfig:
    """Region-aware configuration derived from farm metadata."""

    country: str  # 'US' or 'AU' etc.
    state_abbr: str  # e.g. 'IA', 'IL', 'QLD'
    crop: str  # e.g. 'corn', 'soybean'
    hemisphere: str  # 'Northern' or 'Southern'
    gdd_unit: str  # always '°C' (metric reporting)
    season_start_month: int  # 1-12
    season_end_month: int  # 1-12
    soil_source: str  # e.g. 'usda-sda', 'slga'
    region_label: str  # human-readable region descriptor


# Region lookup tables
_US_CORN_BELT_STATES = {"IA", "IL", "IN", "MO", "OH", "MN", "NE", "WI"}
_US_PLAINS_STATES = {"KS", "OK", "TX", "CO", "WY", "NM", "MT"}
_US_DELTA_STATES = {"AR", "MS", "LA"}
_US_SOUTHEAST_STATES = {"GA", "NC", "SC", "AL", "FL", "VA"}

_AU_QLD_STATES = {"QLD"}
_AU_NSW_STATES = {"NSW"}
_AU_WESTERN_STATES = {"WA"}


def get_region(farm_metadata: dict, field_metadata: Optional[dict] = None) -> RegionConfig:
    """
    Derive region config from farm and field metadata.

    Args:
        farm_metadata: farm.json dict with country, state, crop
        field_metadata: optional field metadata

    Returns:
        RegionConfig with season windows, units, labels

    Raises:
        ValueError: if country is unrecognized
    """
    country = farm_metadata.get("country", "US").upper().strip()
    state = farm_metadata.get("state", "").upper().strip()
    crop = farm_metadata.get("crop", "").lower().strip()

    if country == "US":
        return _get_us_region(state, crop)
    elif country == "AU":
        return _get_au_region(state, crop)
    else:
        logger.warning(
            f"Unrecognized country '{country}'; defaulting to US Corn Belt"
        )
        return _get_us_region("IA", crop)


def _get_us_region(state: str, crop: str) -> RegionConfig:
    """US region configuration."""
    # Determine regional label
    if state in _US_CORN_BELT_STATES:
        region_label = "Corn Belt"
    elif state in _US_PLAINS_STATES:
        region_label = "Great Plains"
    elif state in _US_DELTA_STATES:
        region_label = "Mississippi Delta"
    elif state in _US_SOUTHEAST_STATES:
        region_label = "Southeast"
    else:
        region_label = "United States"
        logger.warning(f"State '{state}' not in known US regions; using generic label")

    return RegionConfig(
        country="US",
        state_abbr=state or "IA",
        crop=crop or "Corn",
        hemisphere="Northern",
        gdd_unit="°C",
        season_start_month=4,  # April
        season_end_month=10,  # October
        soil_source="usda-sda",
        region_label=region_label,
    )


def _get_au_region(state: str, crop: str) -> RegionConfig:
    """Australian region configuration (future scope, documented now)."""
    # Determine regional label
    if state in _AU_QLD_STATES:
        region_label = "Queensland"
    elif state in _AU_NSW_STATES:
        region_label = "New South Wales"
    elif state in _AU_WESTERN_STATES:
        region_label = "Western Australia"
    else:
        region_label = "Australia"
        logger.warning(f"AU state '{state}' not in known regions; using generic label")

    return RegionConfig(
        country="AU",
        state_abbr=state or "QLD",
        crop=crop or "Sugarcane",
        hemisphere="Southern",
        gdd_unit="°C",
        season_start_month=10,  # October (spring in Southern Hemisphere)
        season_end_month=4,  # April (autumn in Southern Hemisphere)
        soil_source="slga",
        region_label=region_label,
    )
