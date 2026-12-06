"""
Data loader: reads runtime outputs only, no downloads.

Missing source → None + reason logged, never a download.
"""

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class GrowerContext:
    """Grower-level context: farm metadata, all fields."""

    grower_slug: str
    farm_slug: str
    farm_metadata: dict
    fields: list  # list of field dicts with field_id, area_acres, etc.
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
        FileNotFoundError: if grower directory missing
        ValueError: if farm.json malformed or no farms found
    """
    grower_path = Path(data_root) / "growers" / grower
    if not grower_path.exists():
        raise FileNotFoundError(f"Grower directory not found: {grower_path}")

    farms_path = grower_path / "farms"
    if not farms_path.exists():
        raise FileNotFoundError(f"Farms directory not found: {farms_path}")

    # Find farm directories
    farm_dirs = [d for d in farms_path.iterdir() if d.is_dir()]
    if not farm_dirs:
        raise ValueError(f"No farms found in {farms_path}")

    if len(farm_dirs) > 1:
        logger.warning(
            f"Multiple farms found for {grower}; using first: {farm_dirs[0].name}"
        )

    farm_path = farm_dirs[0]
    farm_slug = farm_path.name

    # Load farm.json
    farm_json_path = farm_path / "farm.json"
    if not farm_json_path.exists():
        raise FileNotFoundError(f"farm.json not found: {farm_json_path}")

    try:
        with open(farm_json_path) as f:
            farm_metadata = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"farm.json malformed: {farm_json_path}") from e

    # List fields
    fields_path = farm_path / "fields"
    fields = []
    if fields_path.exists():
        for field_dir in sorted(fields_path.iterdir()):
            if field_dir.is_dir():
                # Use directory name as canonical field_id (lowercase)
                field_id = field_dir.name
                # Try to load field metadata if available
                field_json = field_dir / "field.json"
                field_meta = {"field_id": field_id}
                if field_json.exists():
                    try:
                        with open(field_json) as f:
                            loaded_meta = json.load(f)
                            # Keep lowercase field_id from directory, not from JSON
                            loaded_meta["field_id"] = field_id
                            field_meta.update(loaded_meta)
                    except json.JSONDecodeError:
                        logger.debug(f"Could not parse field.json for {field_id}")
                fields.append(field_meta)

    if not fields:
        logger.warning(f"No fields found for {farm_slug}")

    return GrowerContext(
        grower_slug=grower,
        farm_slug=farm_slug,
        farm_metadata=farm_metadata,
        fields=fields,
        data_root=Path(data_root),
    )


def load_weather(ctx: GrowerContext) -> Optional[dict]:
    """
    Load weather tables (precipitation, GDD, temperature).

    Returns:
        Dict indexed by field_id with keys: precipitation_mm, gdd_cumulative, etc.
        None if missing, with reason logged.
    """
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    # Try farm-level weather summary first
    weather_patterns = ["*weather*.csv", "*weather_summary*.csv", "*_summary.csv"]
    result = {}

    for pattern in weather_patterns:
        try:
            matches = list(derived_tables.glob(pattern))
            if matches:
                csv_path = matches[0]
                try:
                    df = pd.read_csv(csv_path)
                    # Index by field_id if present
                    if "field_id" in df.columns:
                        for _, row in df.iterrows():
                            field_id = row["field_id"]
                            result[field_id] = row.to_dict()
                    logger.debug(f"Loaded weather from {csv_path.name}")
                    return result if result else None
                except Exception as e:
                    logger.debug(f"Could not parse {csv_path.name}: {e}")
        except Exception as e:
            logger.debug(f"Weather search failed: {e}")

    logger.warning(
        f"Weather data not found for {ctx.grower_slug}/{ctx.farm_slug}"
    )
    return None


def load_ndvi(ctx: GrowerContext) -> Optional[dict]:
    """
    Load NDVI summaries by field and season.

    Returns:
        Dict indexed by field_id with NDVI stats and anomalies.
        None if missing, with reason logged.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id

        # Try yearly summary first
        ndvi_yearly = field_path / "derived" / "summaries" / "ndvi_yearly_summary.json"
        if ndvi_yearly.exists():
            try:
                with open(ndvi_yearly) as f:
                    result[field_id] = json.load(f)
                continue
            except json.JSONDecodeError as e:
                logger.debug(f"Could not parse {ndvi_yearly}: {e}")

        # Fallback to card summary
        ndvi_card = field_path / "derived" / "summaries" / "ndvi_card_summary.json"
        if ndvi_card.exists():
            try:
                with open(ndvi_card) as f:
                    result[field_id] = json.load(f)
                continue
            except json.JSONDecodeError as e:
                logger.debug(f"Could not parse {ndvi_card}: {e}")

    if not result:
        logger.warning(f"NDVI data not found for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    return result


def load_soil(ctx: GrowerContext) -> Optional[dict]:
    """
    Load SSURGO summary and full tables.

    Returns:
        Dict indexed by field_id with soil properties.
        None if missing, with reason logged.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    # Try farm-level summary first
    farm_summary_patterns = [
        f"{ctx.farm_slug}_ssurgo_summary.csv",
        f"{ctx.farm_slug}_full_ssurgo.csv",
    ]
    derived_tables = farm_path / "derived" / "tables"

    for pattern in farm_summary_patterns:
        csv_path = derived_tables / pattern
        if csv_path.exists():
            try:
                df = pd.read_csv(csv_path)
                if "field_id" in df.columns:
                    for _, row in df.iterrows():
                        field_id = row["field_id"]
                        result[field_id] = row.to_dict()
                logger.debug(f"Loaded soil from {pattern}")
                return result if result else None
            except Exception as e:
                logger.debug(f"Could not parse {pattern}: {e}")

    # Fallback to per-field soil data
    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id

        # Try field soil summary
        soil_summary = field_path / "soil" / "ssurgo_summary.csv"
        if soil_summary.exists():
            try:
                df = pd.read_csv(soil_summary)
                if not df.empty:
                    result[field_id] = df.iloc[0].to_dict()
                continue
            except Exception as e:
                logger.debug(f"Could not parse {soil_summary}: {e}")

        # Fallback to field soil full
        soil_full = field_path / "soil" / "ssurgo_full.csv"
        if soil_full.exists():
            try:
                df = pd.read_csv(soil_full)
                if not df.empty:
                    # Aggregate by horizon
                    agg_dict = {}
                    for col in df.columns:
                        if col not in ["field_id", "mukey", "compname", "comppct_r"]:
                            if df[col].dtype in ["float64", "int64"]:
                                agg_dict[col] = df[col].mean()
                            elif col == "drainagecl":
                                agg_dict[col] = df[col].mode()[0] if not df[col].mode().empty else "Unknown"
                    agg_dict["field_id"] = field_id
                    result[field_id] = agg_dict
                continue
            except Exception as e:
                logger.debug(f"Could not parse {soil_full}: {e}")

    if not result:
        logger.warning(f"Soil data not found for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    return result


def load_rotation(ctx: GrowerContext) -> Optional[dict]:
    """
    Load CDL rotation history and outlook.

    Returns:
        Dict indexed by field_id with rotation_sequence, predicted_next_crop, etc.
        None if missing, with reason logged.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    # Try farm-level rotation/CDL summary
    rotation_patterns = ["*cdl*.csv", "*rotation*.csv", "*crop*.csv"]

    for pattern in rotation_patterns:
        try:
            matches = list(derived_tables.glob(pattern))
            if matches:
                csv_path = matches[0]
                try:
                    df = pd.read_csv(csv_path)
                    if "field_id" in df.columns:
                        for _, row in df.iterrows():
                            field_id = row["field_id"]
                            result[field_id] = row.to_dict()
                    logger.debug(f"Loaded rotation from {csv_path.name}")
                    return result if result else None
                except Exception as e:
                    logger.debug(f"Could not parse {csv_path.name}: {e}")
        except Exception as e:
            logger.debug(f"Rotation search failed: {e}")

    logger.warning(
        f"Rotation data not found for {ctx.grower_slug}/{ctx.farm_slug}"
    )
    return None


def load_geojson(ctx: GrowerContext) -> Optional[dict]:
    """
    Load field boundary and soil-type GeoJSON.

    Returns:
        Dict indexed by field_id with GeoJSON FeatureCollections.
        None if missing, with reason logged.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id

        # Try soil types first (preferred)
        soil_geojson = field_path / "soil" / "ssurgo_soil_types.geojson"
        if soil_geojson.exists():
            try:
                with open(soil_geojson) as f:
                    result[field_id] = json.load(f)
                continue
            except json.JSONDecodeError as e:
                logger.debug(f"Could not parse {soil_geojson}: {e}")

        # Fallback to field boundaries
        for boundary_name in ["boundaries.geojson", "geom.geojson", "field.geojson"]:
            boundary_path = field_path / boundary_name
            if boundary_path.exists():
                try:
                    with open(boundary_path) as f:
                        result[field_id] = json.load(f)
                    break
                except json.JSONDecodeError as e:
                    logger.debug(f"Could not parse {boundary_path}: {e}")

    if not result:
        logger.warning(f"GeoJSON not found for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    return result
