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

    Aggregates daily weather to growing-season sums/means per field-year (2021-2025).
    Returns:
        Dict indexed by field_id with:
            {
                "precip_mm": float (mean seasonal sum),
                "gdd": float (mean seasonal GDD, in °F for US, °C for AU),
                "gdd_unit": str ("°F" or "°C"),
                "heat_days": float (mean count of T2M_MAX > 32°C),
                "years": [2021, 2022, ...],
                "by_year": [
                    {"year": 2021, "precip_mm": X, "gdd": Y, "heat_days": Z},
                    ...
                ],
                "context_uniform": bool (True if spread is <0.5% of mean),
                "region": str (from RegionConfig)
            }
        None if missing, with reason logged.

    Note: Weather is computed at a grid cell level and may be uniform across
    all fields in a farm. When context_uniform=True, weather did not drive
    field-level ranking and should be shown as farm-level context only.
    """
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    weather_patterns = ["*weather*.csv", "*weather_summary*.csv"]
    result = {}

    for pattern in weather_patterns:
        try:
            matches = list(derived_tables.glob(pattern))
            if not matches:
                continue
            
            csv_path = matches[0]
            try:
                df = pd.read_csv(csv_path, parse_dates=["date"])
                
                # Get region for season windows
                from regions import get_region
                region = get_region(ctx.farm_metadata)
                start_month = region.season_start_month
                end_month = region.season_end_month
                
                # Filter to growing season
                df_season = df[(df.date.dt.month >= start_month) & (df.date.dt.month <= end_month)].copy()
                if df_season.empty:
                    logger.debug(f"No growing season data in {csv_path.name}")
                    continue
                
                # Add year column
                df_season["year"] = df_season.date.dt.year
                
                # Compute GDD: (Tmax + Tmin)/2 - 10°C, floor at 0
                # Input is in °C (NASA POWER)
                df_season["gdd_c"] = ((df_season["T2M_MAX"] + df_season["T2M_MIN"]) / 2 - 10).clip(lower=0)
                
                # Heat days: count where T2M_MAX > 32°C
                df_season["heat_day"] = (df_season["T2M_MAX"] > 32).astype(int)
                
                # Aggregate per field-year
                agg = df_season.groupby(["field_id", "year"]).agg(
                    precip=("PRECTOTCORR", "sum"),
                    gdd_c=("gdd_c", "sum"),
                    heat_days=("heat_day", "sum"),
                ).reset_index()
                
                # Average over years per field
                field_means = agg.groupby("field_id").agg(
                    precip_mm=("precip", "mean"),
                    gdd_c=("gdd_c", "mean"),
                    heat_days=("heat_days", "mean"),
                ).reset_index()
                
                years_in_data = sorted(agg["year"].unique().tolist())
                
                # Convert GDD from °C to °F for US, keep °C for AU
                if region.gdd_unit == "°F":
                    field_means["gdd"] = field_means["gdd_c"] * 1.8
                    agg["gdd"] = agg["gdd_c"] * 1.8
                else:
                    field_means["gdd"] = field_means["gdd_c"]
                    agg["gdd"] = agg["gdd_c"]
                
                # Check if weather is uniform across fields (spread < 0.5% of mean)
                precip_spread = field_means["precip_mm"].std() / (field_means["precip_mm"].mean() + 1e-6)
                gdd_spread = field_means["gdd"].std() / (field_means["gdd"].mean() + 1e-6)
                heat_spread = field_means["heat_days"].std() / (field_means["heat_days"].mean() + 1e-6)
                context_uniform = (precip_spread < 0.005) and (gdd_spread < 0.005) and (heat_spread < 0.005)
                
                # Build result dict with by_year series
                for _, row in field_means.iterrows():
                    field_id = row["field_id"]
                    # Get year-by-year for this field
                    by_year = []
                    field_agg = agg[agg["field_id"] == field_id].sort_values("year")
                    for _, year_row in field_agg.iterrows():
                        by_year.append({
                            "year": int(year_row["year"]),
                            "precip_mm": float(year_row["precip"]),
                            "gdd": float(year_row["gdd"]),
                            "heat_days": int(year_row["heat_days"]),
                        })
                    
                    result[field_id] = {
                        "precip_mm": float(row["precip_mm"]),
                        "gdd": float(row["gdd"]),
                        "gdd_unit": region.gdd_unit,
                        "heat_days": float(row["heat_days"]),
                        "years": years_in_data,
                        "by_year": by_year,
                        "context_uniform": context_uniform,
                        "region": region.region_label,
                    }
                
                logger.debug(f"Loaded weather from {csv_path.name}; context_uniform={context_uniform}")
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

    Prefers ndvi_card_summary.json (has mean_ndvi and peak_95 values per crop).
    Returns per-crop NDVI stats with season counts for confidence assessment.

    Returns:
        Dict indexed by field_id with:
            {
                "by_crop": {
                    "corn": {"mean_ndvi": float, "peak_95": float, "n_years": int, "years": [...]},
                    "soybean": {"mean_ndvi": float, ...},
                    ...
                },
                "years_available": [2021, 2022, ...]
            }
        None if missing, with reason logged.

    Note: NDVI is computed from relatively few satellite scenes per crop per field.
    Fields with <3 seasons of data for a crop should be flagged as low-confidence
    when used in scoring or display.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id

        # Prefer card summary (has NDVI mean values per crop)
        ndvi_card = field_path / "derived" / "summaries" / "ndvi_card_summary.json"
        if ndvi_card.exists():
            try:
                with open(ndvi_card) as f:
                    card_data = json.load(f)
                
                # Extract per-crop NDVI stats from cards
                by_crop = {}
                for crop_key in ["corn", "soybean"]:
                    if crop_key in card_data.get("cards", {}):
                        card = card_data["cards"][crop_key]
                        years = card.get("years", [])
                        by_crop[crop_key] = {
                            "mean_ndvi": card.get("mean_ndvi"),
                            "n_years": len(years),
                            "years": years,
                        }
                        # Also add peak_95 if available
                        peak_key = f"{crop_key}_peak_95"
                        if peak_key in card_data.get("cards", {}):
                            by_crop[crop_key]["peak_95"] = card_data["cards"][peak_key].get("mean_ndvi")
                
                # Fallback to yearly summary for crop-year mapping if card is sparse
                years_available = set()
                ndvi_yearly = field_path / "derived" / "summaries" / "ndvi_yearly_summary.json"
                if ndvi_yearly.exists():
                    try:
                        with open(ndvi_yearly) as f:
                            yearly_data = json.load(f)
                            years_available = {y["year"] for y in yearly_data.get("years", [])}
                    except json.JSONDecodeError:
                        pass
                
                if by_crop:
                    result[field_id] = {
                        "by_crop": by_crop,
                        "years_available": sorted(list(years_available)) if years_available else [],
                    }
                    continue
            except json.JSONDecodeError as e:
                logger.debug(f"Could not parse {ndvi_card}: {e}")

        # Fallback to yearly summary (metadata only, no values)
        ndvi_yearly = field_path / "derived" / "summaries" / "ndvi_yearly_summary.json"
        if ndvi_yearly.exists():
            try:
                with open(ndvi_yearly) as f:
                    yearly_data = json.load(f)
                    years = yearly_data.get("years", [])
                    by_crop = {}
                    for year_obj in years:
                        crop_name = year_obj.get("crop_name", "Unknown")
                        # Group by crop name
                        if crop_name not in by_crop:
                            by_crop[crop_name.lower()] = {"n_years": 0, "years": []}
                        by_crop[crop_name.lower()]["n_years"] += 1
                        by_crop[crop_name.lower()]["years"].append(year_obj["year"])
                    
                    if by_crop:
                        result[field_id] = {
                            "by_crop": by_crop,
                            "years_available": [y["year"] for y in years],
                        }
                        continue
            except json.JSONDecodeError as e:
                logger.debug(f"Could not parse {ndvi_yearly}: {e}")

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

    Prefers the full 2021-2025 composition table; falls back to individual year files.
    Returns:
        Dict indexed by field_id with:
            {
                "rotation_sequence": [crop_name, ...] by year 2021-2025,
                "years": [2021, 2022, ...],
                "corn_years": int (count of Corn years),
                "soybean_years": int (count of Soybean years),
                "distinct_crops": int (count of unique crops),
                "alternation_rate": float (0-1; fraction of adjacent years where crop changes),
                "crop_diversity": float (1 / distinct_crops)
            }
        None if missing, with reason logged.

    Note: Rotation diversity does not indicate good or bad management. Continuous
    corn and strict corn/soybean rotation are both legitimate systems. This metric
    simply quantifies how often the dominant crop changes year-to-year.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    # Try full composition first (best, 2021-2025)
    full_patterns = [
        f"{ctx.farm_slug}_cdl_2021_2025_full_composition.csv",
        f"{ctx.farm_slug}_cdl_full_composition.csv",
        "*cdl*full*composition*.csv",
    ]
    
    df_rotation = None
    for pattern in full_patterns:
        try:
            if pattern.startswith(ctx.farm_slug):
                csv_path = derived_tables / pattern
                if csv_path.exists():
                    try:
                        df_rotation = pd.read_csv(csv_path)
                        logger.debug(f"Loaded rotation from {pattern}")
                        break
                    except Exception as e:
                        logger.debug(f"Could not parse {pattern}: {e}")
            else:
                matches = list(derived_tables.glob(pattern))
                if matches:
                    try:
                        df_rotation = pd.read_csv(matches[0])
                        logger.debug(f"Loaded rotation from {matches[0].name}")
                        break
                    except Exception as e:
                        logger.debug(f"Could not parse {matches[0].name}: {e}")
        except Exception as e:
            logger.debug(f"Rotation search (full) failed: {e}")
    
    # Fallback to individual year files if no full composition
    if df_rotation is None:
        try:
            dfs = []
            for year in range(2021, 2026):
                year_pattern = f"{ctx.farm_slug}_{year}_cdl.csv"
                csv_path = derived_tables / year_pattern
                if csv_path.exists():
                    try:
                        df = pd.read_csv(csv_path)
                        dfs.append(df)
                    except Exception as e:
                        logger.debug(f"Could not parse {year_pattern}: {e}")
            if dfs:
                df_rotation = pd.concat(dfs, ignore_index=True)
                logger.debug(f"Loaded rotation from {len(dfs)} individual year files")
        except Exception as e:
            logger.debug(f"Rotation search (yearly) failed: {e}")
    
    if df_rotation is None or df_rotation.empty:
        logger.warning(f"Rotation data not found for {ctx.grower_slug}/{ctx.farm_slug}")
        return None
    
    # Pivot: for each field-year, take dominant crop (highest pct)
    if "field_id" not in df_rotation.columns or "year" not in df_rotation.columns:
        logger.warning(f"Rotation table missing field_id or year column")
        return None
    
    # Sort by pct descending and take first per field-year (dominant)
    if "pct" in df_rotation.columns:
        df_rotation = df_rotation.sort_values(["field_id", "year", "pct"], ascending=[True, True, False])
    
    # Group by field-year, take first (dominant)
    df_dominant = df_rotation.groupby(["field_id", "year"]).first().reset_index()
    
    # Pivot to get sequence per field
    for field_id in df_dominant["field_id"].unique():
        df_field = df_dominant[df_dominant["field_id"] == field_id].sort_values("year")
        
        years = sorted(df_field["year"].unique().tolist())
        crops = df_field["crop_name"].tolist()
        
        # Count distinct crops and years
        distinct_crops = len(set(crops))
        corn_years = sum(1 for c in crops if c and "corn" in c.lower())
        soybean_years = sum(1 for c in crops if c and "soybean" in c.lower())
        
        # Alternation rate: fraction of adjacent year pairs where crop changes
        alternations = 0
        for i in range(len(crops) - 1):
            if crops[i] != crops[i + 1]:
                alternations += 1
        alternation_rate = alternations / max(len(crops) - 1, 1) if len(crops) > 1 else 0.0
        
        result[field_id] = {
            "rotation_sequence": crops,
            "years": years,
            "corn_years": int(corn_years),
            "soybean_years": int(soybean_years),
            "distinct_crops": int(distinct_crops),
            "alternation_rate": float(alternation_rate),
            "crop_diversity": 1.0 / max(distinct_crops, 1),
        }
    
    if not result:
        logger.warning(f"Rotation data could not be parsed for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    return result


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


def load_field_boundaries(ctx: GrowerContext) -> Optional[dict]:
    """
    Load field boundary GeoJSON only (not soil types).

    Returns:
        Dict indexed by field_id with GeoJSON FeatureCollections (boundaries).
        None if missing, with reason logged.
    """
    result = {}
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug

    for field in ctx.fields:
        field_id = field["field_id"]
        field_path = farm_path / "fields" / field_id

        # Try named boundary files
        for boundary_name in ["boundary/field_boundary.geojson", "boundaries.geojson", "geom.geojson", "field.geojson"]:
            boundary_path = field_path / boundary_name
            if boundary_path.exists():
                try:
                    with open(boundary_path) as f:
                        geojson = json.load(f)
                        result[field_id] = geojson
                    logger.debug(f"Loaded boundary for {field_id}")
                    break
                except json.JSONDecodeError as e:
                    logger.debug(f"Could not parse {boundary_path}: {e}")

    if not result:
        logger.warning(f"Field boundaries not found for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    return result


def load_soil_texture(ctx: GrowerContext) -> Optional[pd.DataFrame]:
    """
    Load soil texture data (sand, silt, clay) for all fields.

    Returns:
        DataFrame with field_id, clay, sand, silt, compname, comppct.
        None if missing, with reason logged.
    """
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    # Try farm-level full SSURGO first
    full_patterns = [
        f"{ctx.farm_slug}_full_ssurgo.csv",
        "*.full_ssurgo.csv",
    ]

    for pattern in full_patterns:
        try:
            if pattern.startswith(ctx.farm_slug):
                csv_path = derived_tables / pattern
                if csv_path.exists():
                    try:
                        df = pd.read_csv(csv_path)
                        if "claytotal_r" in df.columns and "sandtotal_r" in df.columns:
                            # Compute silt
                            df["silt"] = (100 - df["claytotal_r"] - df["sandtotal_r"]).clip(lower=0)
                            df = df.rename(columns={"claytotal_r": "clay", "sandtotal_r": "sand"})
                            logger.debug(f"Loaded soil texture from {pattern}")
                            return df[["field_id", "clay", "sand", "silt", "compname", "comppct_r"]]
                    except Exception as e:
                        logger.debug(f"Could not parse {pattern}: {e}")
            else:
                matches = list(derived_tables.glob(pattern))
                if matches:
                    try:
                        df = pd.read_csv(matches[0])
                        if "claytotal_r" in df.columns and "sandtotal_r" in df.columns:
                            df["silt"] = (100 - df["claytotal_r"] - df["sandtotal_r"]).clip(lower=0)
                            df = df.rename(columns={"claytotal_r": "clay", "sandtotal_r": "sand"})
                            logger.debug(f"Loaded soil texture from {matches[0].name}")
                            return df[["field_id", "clay", "sand", "silt", "compname", "comppct_r"]]
                    except Exception as e:
                        logger.debug(f"Could not parse {matches[0].name}: {e}")
        except Exception as e:
            logger.debug(f"Soil texture search failed: {e}")

    logger.warning(f"Soil texture data not found for {ctx.grower_slug}/{ctx.farm_slug}")
    return None
