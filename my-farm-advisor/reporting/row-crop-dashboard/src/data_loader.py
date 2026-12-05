"""
Data loader: reads runtime outputs only, no downloads.

Missing source → None + reason, never a download.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import json


@dataclass
class GrowerContext:
    """Grower-level context: farm metadata, all fields."""

    grower_slug: str
    farm_slug: str
    farm_metadata: dict
    fields: list  # list of field dicts
    data_root: Path


def load_grower_context(grower: str, data_root: Path) -> GrowerContext:
    """
    Load grower context: farm metadata and field listing.

    Args:
        grower: grower slug
        data_root: data-pipeline root

    Returns:
        GrowerContext with farm metadata and field list

    Raises:
        NotImplementedError: if logic is not yet written
    """
    raise NotImplementedError("Grower context loading not yet implemented")


def load_weather(ctx: GrowerContext) -> Optional[dict]:
    """
    Load weather tables (precipitation, GDD, temperature).

    Returns None if missing, with reason in log message.
    """
    raise NotImplementedError("Weather loading not yet implemented")


def load_ndvi(ctx: GrowerContext) -> Optional[dict]:
    """
    Load NDVI summaries by field and season.

    Returns None if missing, with reason in log message.
    """
    raise NotImplementedError("NDVI loading not yet implemented")


def load_soil(ctx: GrowerContext) -> Optional[dict]:
    """
    Load SSURGO summary and full tables.

    Returns None if missing, with reason in log message.
    """
    raise NotImplementedError("Soil loading not yet implemented")


def load_rotation(ctx: GrowerContext) -> Optional[dict]:
    """
    Load CDL rotation history and outlook.

    Returns None if missing, with reason in log message.
    """
    raise NotImplementedError("Rotation loading not yet implemented")


def load_geojson(ctx: GrowerContext) -> Optional[dict]:
    """
    Load field boundary and soil-type GeoJSON.

    Returns None if missing, with reason in log message.
    """
    raise NotImplementedError("GeoJSON loading not yet implemented")
