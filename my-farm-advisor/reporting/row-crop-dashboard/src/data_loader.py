"""
Data loader: reads runtime outputs only, no downloads.

Missing source → None + reason logged, never a download.
"""

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

from texture import classify as classify_texture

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
                "gdd": float (mean seasonal GDD, base 10 °C, in °C),
                "gdd_unit": str ("°C"),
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
                
                # GDD is reported in °C (base 10 °C) for every region.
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

    # Try farm-level summary first. Farm slugs use hyphens while derived table
    # names use underscores (e.g. ia_grower_iowa_ssurgo_summary.csv).
    normalized = ctx.farm_slug.replace("-", "_")
    farm_summary_patterns = [
        f"{ctx.farm_slug}_ssurgo_summary.csv",
        f"{normalized}_ssurgo_summary.csv",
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
        DataFrame with field_id, clay, sand, silt, compname, comppct_r.
        None if missing, with reason logged.
    """
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived_tables = farm_path / "derived" / "tables"

    # Real farm-level tables use underscores (e.g. ia_grower_iowa_full_ssurgo.csv)
    # while farm_slug uses hyphens, so normalize and also glob for variants.
    normalized = ctx.farm_slug.replace("-", "_")
    candidates = []
    if derived_tables.exists():
        candidates.append(derived_tables / f"{normalized}_full_ssurgo.csv")
        candidates.append(derived_tables / f"{normalized}_ssurgo_full.csv")
        candidates.extend(sorted(derived_tables.glob("*_full_ssurgo.csv")))
        candidates.extend(sorted(derived_tables.glob("*ssurgo*full*.csv")))

    # De-duplicate while preserving order.
    seen = set()
    unique_candidates = []
    for path in candidates:
        if path not in seen:
            seen.add(path)
            unique_candidates.append(path)

    def _parse(path: Path) -> Optional[pd.DataFrame]:
        try:
            df = pd.read_csv(path)
        except Exception as e:
            logger.debug(f"Could not read {path}: {e}")
            return None

        if "field_id" not in df.columns:
            return None
        if "claytotal_r" not in df.columns or "sandtotal_r" not in df.columns:
            return None

        out = pd.DataFrame({
            "field_id": df["field_id"],
            "clay": pd.to_numeric(df["claytotal_r"], errors="coerce"),
            "sand": pd.to_numeric(df["sandtotal_r"], errors="coerce"),
        })
        if "silttotal_r" in df.columns:
            out["silt"] = pd.to_numeric(df["silttotal_r"], errors="coerce")
        else:
            out["silt"] = 100.0 - out["clay"] - out["sand"]

        out["compname"] = df["compname"] if "compname" in df.columns else None
        out["comppct_r"] = (
            pd.to_numeric(df["comppct_r"], errors="coerce")
            if "comppct_r" in df.columns
            else float("nan")
        )

        out = out.dropna(subset=["field_id", "clay", "sand", "silt"])
        if out.empty:
            return None

        # Ternary plots require clay + sand + silt == 100; normalize defensively.
        total = out[["clay", "sand", "silt"]].sum(axis=1)
        out = out[total > 0].copy()
        total = total[total > 0]
        for col in ("clay", "sand", "silt"):
            out[col] = out[col] / total * 100.0

        return out if not out.empty else None

    # Prefer a farm-level full SSURGO table.
    for path in unique_candidates:
        if path.exists():
            parsed = _parse(path)
            if parsed is not None:
                logger.debug(f"Loaded soil texture from {path}")
                return parsed

    # Fallback: combine per-field ssurgo_full.csv tables.
    frames = []
    for field in ctx.fields:
        field_id = field["field_id"]
        field_csv = farm_path / "fields" / field_id / "soil" / "ssurgo_full.csv"
        if field_csv.exists():
            parsed = _parse(field_csv)
            if parsed is not None:
                parsed["field_id"] = field_id
                frames.append(parsed)

    if frames:
        df = pd.concat(frames, ignore_index=True)
        logger.debug(
            f"Loaded soil texture from per-field SSURGO ({len(frames)} fields)"
        )
        return df

    logger.warning(f"Soil texture data not found for {ctx.grower_slug}/{ctx.farm_slug}")
    return None


# ---------------------------------------------------------------------------
# SSURGO horizon, restriction, and soil-type detail loaders
# ---------------------------------------------------------------------------

def _read_full_ssurgo(ctx: GrowerContext) -> Optional[pd.DataFrame]:
    """Read the farm-level full SSURGO table, falling back to per-field files."""
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived = farm_path / "derived" / "tables"
    normalized = ctx.farm_slug.replace("-", "_")

    candidates = []
    if derived.exists():
        candidates.append(derived / f"{normalized}_full_ssurgo.csv")
        candidates.append(derived / f"{normalized}_ssurgo_full.csv")
        candidates.extend(sorted(derived.glob("*_full_ssurgo.csv")))
        candidates.extend(sorted(derived.glob("*ssurgo*full*.csv")))

    seen = set()
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        if path.exists():
            try:
                df = pd.read_csv(path)
                if "field_id" in df.columns:
                    logger.debug(f"Loaded full SSURGO from {path}")
                    return df
            except Exception as e:
                logger.debug(f"Could not parse {path}: {e}")

    frames = []
    for field in ctx.fields:
        field_id = field["field_id"]
        csv_path = farm_path / "fields" / field_id / "soil" / "ssurgo_full.csv"
        if csv_path.exists():
            try:
                part = pd.read_csv(csv_path)
                if "field_id" not in part.columns:
                    part["field_id"] = field_id
                frames.append(part)
            except Exception as e:
                logger.debug(f"Could not parse {csv_path}: {e}")

    if frames:
        logger.debug(f"Loaded full SSURGO from {len(frames)} per-field tables")
        return pd.concat(frames, ignore_index=True)
    return None


def load_soil_horizons(ctx: GrowerContext) -> Optional[pd.DataFrame]:
    """
    Load SSURGO horizon detail for all fields.

    Returns a tidy DataFrame with one row per component horizon:
        field_id, map_unit, component, component_pct, drainage, top_cm,
        bottom_cm, thickness_cm, clay, silt, sand, texture_class, om, ph,
        awc, cec, bulk_density
    """
    df = _read_full_ssurgo(ctx)
    if df is None or df.empty:
        logger.warning(f"No full SSURGO table for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    def col(name):
        if name in df.columns:
            return df[name]
        return pd.Series([None] * len(df), index=df.index)

    numeric_cols = {
        "component_pct": "comppct_r",
        "top_cm": "hzdept_r",
        "bottom_cm": "hzdepb_r",
        "clay": "claytotal_r",
        "sand": "sandtotal_r",
        "silt": "silttotal_r",
        "om": "om_r",
        "ph": "ph1to1h2o_r",
        "awc": "awc_r",
        "cec": "cec7_r",
        "bulk_density": "dbthirdbar_r",
    }

    out = pd.DataFrame({
        "field_id": col("field_id").astype(str),
        "map_unit": col("mukey").astype(str),
        "component": col("compname").astype(str),
        "drainage": col("drainagecl").astype(str),
    })
    for target, source in numeric_cols.items():
        out[target] = pd.to_numeric(col(source), errors="coerce")

    out = out.dropna(subset=["top_cm", "bottom_cm"]).copy()
    out["top_cm"] = out["top_cm"].clip(lower=0)
    out["bottom_cm"] = out["bottom_cm"].clip(lower=0)
    out["thickness_cm"] = (out["bottom_cm"] - out["top_cm"]).clip(lower=0)

    # Normalise the three texture fractions to 100 where present.
    for name in ("clay", "sand", "silt"):
        out[name] = pd.to_numeric(out[name], errors="coerce").astype(float)
    tex = out[["clay", "sand", "silt"]]
    total = tex.sum(axis=1)
    valid = total > 0
    for name in ("clay", "sand", "silt"):
        out.loc[valid, name] = out.loc[valid, name] / total[valid] * 100.0

    out["texture_class"] = [
        classify_texture(clay, silt, sand)
        for clay, silt, sand in zip(out["clay"], out["silt"], out["sand"])
    ]

    out = out.dropna(subset=["field_id"])
    if out.empty:
        return None
    logger.debug(f"Loaded {len(out)} SSURGO horizons for {ctx.grower_slug}")
    return out.reset_index(drop=True)


def load_soil_restrictions(ctx: GrowerContext) -> Optional[pd.DataFrame]:
    """
    Load SSURGO restriction records for the farm.

    Returns a DataFrame with field_id, component, kind, top_cm, bottom_cm,
    and hardness (or None when no restrictions are recorded).
    """
    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    derived = farm_path / "derived" / "tables"
    candidates = []
    if derived.exists():
        candidates.extend(sorted(derived.glob("*ssurgo_restrictions.csv")))

    frames = []
    for path in candidates:
        try:
            df = pd.read_csv(path)
        except Exception as e:
            logger.debug(f"Could not parse {path}: {e}")
            continue
        if df.empty:
            continue
        field_col = "field_slug" if "field_slug" in df.columns else "field_id"
        out = pd.DataFrame({
            "field_id": df[field_col].astype(str) if field_col in df.columns else "",
            "component": df["compname"].astype(str) if "compname" in df.columns else "",
            "kind": df["reskind"].astype(str) if "reskind" in df.columns else "",
            "top_cm": pd.to_numeric(df.get("resdept_r"), errors="coerce"),
            "bottom_cm": pd.to_numeric(df.get("resdepb_r"), errors="coerce"),
            "hardness": df["reshard"].astype(str) if "reshard" in df.columns else "",
        })
        frames.append(out)

    if not frames:
        return None

    restrictions = pd.concat(frames, ignore_index=True)
    restrictions = restrictions.dropna(subset=["field_id"])
    if restrictions.empty:
        return None
    logger.debug(f"Loaded {len(restrictions)} SSURGO restrictions for {ctx.grower_slug}")
    return restrictions.reset_index(drop=True)


def _ring_area(coords) -> float:
    """Signed planar area of a closed ring (degrees^2)."""
    if not coords or len(coords) < 3:
        return 0.0
    total = 0.0
    for i in range(len(coords) - 1):
        x1, y1 = coords[i][0], coords[i][1]
        x2, y2 = coords[i + 1][0], coords[i + 1][1]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def _geometry_area(geom) -> float:
    """Planar area of a Polygon/MultiPolygon geometry."""
    if not geom:
        return 0.0
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon":
        if not coords:
            return 0.0
        area = _ring_area(coords[0])
        for hole in coords[1:]:
            area -= _ring_area(hole)
        return max(area, 0.0)
    if gtype == "MultiPolygon":
        return sum(_geometry_area({"type": "Polygon", "coordinates": poly}) for poly in coords)
    return 0.0


def _rdp(points, epsilon: float):
    """Iterative Ramer-Douglas-Peucker simplification."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last <= first + 1:
            continue
        x1, y1 = points[first][0], points[first][1]
        x2, y2 = points[last][0], points[last][1]
        dx, dy = x2 - x1, y2 - y1
        denom = math.hypot(dx, dy)
        max_dist = -1.0
        index = -1
        for i in range(first + 1, last):
            x, y = points[i][0], points[i][1]
            if denom == 0:
                dist = math.hypot(x - x1, y - y1)
            else:
                dist = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / denom
            if dist > max_dist:
                max_dist = dist
                index = i
        if max_dist > epsilon and index > 0:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return [point for point, flag in zip(points, keep) if flag]


def _simplify_ring(coords, tolerance: float):
    """Simplify and round a ring, retaining closure and at least 4 points."""
    if not coords:
        return coords
    simplified = _rdp([(p[0], p[1]) for p in coords], tolerance)
    rounded = []
    for x, y in simplified:
        point = [round(float(x), 4), round(float(y), 4)]
        if not rounded or rounded[-1] != point:
            rounded.append(point)
    if len(rounded) < 4:
        rounded = [[round(float(p[0]), 4), round(float(p[1]), 4)] for p in coords]
    if rounded[0] != rounded[-1]:
        rounded.append(list(rounded[0]))
    return rounded


def _simplify_geometry(geom, tolerance: float = 0.00012):
    """Simplify a GeoJSON Polygon/MultiPolygon in place-safe fashion."""
    if not geom:
        return geom
    gtype = geom.get("type")
    coords = geom.get("coordinates") or []
    if gtype == "Polygon":
        return {
            "type": "Polygon",
            "coordinates": [_simplify_ring(ring, tolerance) for ring in coords],
        }
    if gtype == "MultiPolygon":
        return {
            "type": "MultiPolygon",
            "coordinates": [
                [_simplify_ring(ring, tolerance) for ring in poly] for poly in coords
            ],
        }
    return geom


def _component_aggregates(horizons: pd.DataFrame) -> dict:
    """Thickness-weighted attributes per (field, map unit, component)."""
    aggregates = {}
    for keys, sub in horizons.groupby(
        ["field_id", "map_unit", "component"], dropna=False
    ):
        field_id, map_unit, component = keys
        weights = sub["thickness_cm"].fillna(0.0)

        def weighted(name):
            values = sub[name]
            mask = values.notna() & (weights > 0)
            if mask.any():
                return float((values[mask] * weights[mask]).sum() / weights[mask].sum())
            if values.notna().any():
                return float(values.mean())
            return None

        drainage = None
        if sub["drainage"].notna().any():
            drainage = str(sub["drainage"].dropna().iloc[0])
        component_pct = None
        if sub["component_pct"].notna().any():
            component_pct = float(sub["component_pct"].max())

        aggregates[(str(field_id), str(map_unit), str(component))] = {
            "clay": weighted("clay"),
            "silt": weighted("silt"),
            "sand": weighted("sand"),
            "om": weighted("om"),
            "ph": weighted("ph"),
            "awc": weighted("awc"),
            "cec": weighted("cec"),
            "bd": weighted("bulk_density"),
            "drain": drainage,
            "component_pct": component_pct,
        }
    return aggregates


def load_soil_types(ctx: GrowerContext) -> Optional[dict]:
    """
    Load and enrich per-field SSURGO soil-type polygons.

    Returns a dict: field_id -> GeoJSON FeatureCollection. Each feature carries
    the map-unit component attributes (texture class, clay/silt/sand, OM, pH,
    AWC, CEC, bulk density, drainage) and its share of the field area.
    """
    horizons = load_soil_horizons(ctx)
    aggregates = _component_aggregates(horizons) if horizons is not None else {}

    farm_path = ctx.data_root / "growers" / ctx.grower_slug / "farms" / ctx.farm_slug
    result = {}
    total_features = 0

    for field in ctx.fields:
        field_id = field["field_id"]
        path = farm_path / "fields" / field_id / "soil" / "ssurgo_soil_types.geojson"
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.debug(f"Could not parse {path}: {e}")
            continue

        features = []
        areas = []
        for feature in data.get("features", []):
            props = feature.get("properties") or {}
            geometry = feature.get("geometry")
            if not geometry:
                continue

            feature_field = (
                props.get("field_id_1")
                or props.get("field_id_2")
                or field_id
            )
            map_unit = str(props.get("mukey") or "")
            component = str(props.get("compname") or "")
            key = (str(feature_field), map_unit, component)
            attrs = aggregates.get(key, {})

            clay = attrs.get("clay")
            silt = attrs.get("silt")
            sand = attrs.get("sand")
            texture = classify_texture(clay, silt, sand) if clay is not None else "Unknown"

            area = _geometry_area(geometry)
            areas.append(area)

            features.append({
                "type": "Feature",
                "geometry": _simplify_geometry(geometry),
                "properties": {
                    "mupolygonkey": str(props.get("mupolygonkey") or ""),
                    "mukey": map_unit,
                    "compname": component,
                    "texture": texture,
                    "clay": round(clay, 1) if clay is not None else None,
                    "silt": round(silt, 1) if silt is not None else None,
                    "sand": round(sand, 1) if sand is not None else None,
                    "om": round(attrs["om"], 2) if attrs.get("om") is not None else None,
                    "ph": round(attrs["ph"], 2) if attrs.get("ph") is not None else None,
                    "awc": round(attrs["awc"], 3) if attrs.get("awc") is not None else None,
                    "cec": round(attrs["cec"], 1) if attrs.get("cec") is not None else None,
                    "bd": round(attrs["bd"], 2) if attrs.get("bd") is not None else None,
                    "drain": attrs.get("drain"),
                    "share": None,
                },
            })

        if not features:
            continue

        total_area = sum(areas)
        for feature, area in zip(features, areas):
            feature["properties"]["share"] = (
                round(area / total_area * 100.0, 1) if total_area > 0 else None
            )

        result[field_id] = {"type": "FeatureCollection", "features": features}
        total_features += len(features)

    if not result:
        logger.warning(f"No soil-type polygons for {ctx.grower_slug}/{ctx.farm_slug}")
        return None

    logger.debug(
        f"Loaded {total_features} soil-type polygons across {len(result)} fields "
        f"for {ctx.grower_slug}"
    )
    return result


DRAINAGE_ORDER = [
    "Excessively drained",
    "Somewhat excessively drained",
    "Well drained",
    "Moderately well drained",
    "Somewhat poorly drained",
    "Poorly drained",
    "Very poorly drained",
]

DRAINAGE_SCORE = {
    "Excessively drained": 1.0,
    "Somewhat excessively drained": 0.95,
    "Well drained": 0.9,
    "Moderately well drained": 0.8,
    "Somewhat poorly drained": 0.55,
    "Poorly drained": 0.3,
    "Very poorly drained": 0.1,
}

# The brief and Soil Detail treat "poorly drained share" as poorly + very
# poorly only. "Somewhat poorly drained" is a separate, intermediate class.
POOR_DRAINAGE_CLASSES = ("Poorly drained", "Very poorly drained")


def poor_share_strict(profile: Optional[dict]) -> Optional[float]:
    """Area share of poorly + very poorly drained classes, as a 0-1 fraction."""
    mix = (profile or {}).get("mix") or []
    total = sum(float(item.get("pct") or 0.0) for item in mix)
    if total <= 0:
        return None
    poor = sum(
        float(item.get("pct") or 0.0)
        for item in mix
        if item.get("class") in POOR_DRAINAGE_CLASSES
    )
    return round(min(1.0, poor / total), 3)


def _drainage_label(value) -> str:
    """Return a clean drainage-class label for a possibly-missing value."""
    if value is None:
        return "Unknown"
    try:
        if pd.isna(value):
            return "Unknown"
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or "Unknown"


def _drainage_component_rows(soil_horizons: Optional[pd.DataFrame]) -> dict:
    """Index components by field and map unit for area-weighted drainage."""
    rows = {}
    if soil_horizons is None or soil_horizons.empty:
        return rows

    dedup = soil_horizons.drop_duplicates(["field_id", "map_unit", "component"])
    for _, row in dedup.iterrows():
        field_id = str(row.get("field_id"))
        map_unit = str(row.get("map_unit"))
        component = _drainage_label(row.get("component"))
        try:
            component_pct = float(row.get("component_pct"))
        except (TypeError, ValueError):
            component_pct = 1.0
        if not math.isfinite(component_pct) or component_pct <= 0:
            component_pct = 1.0
        rows.setdefault(field_id, {}).setdefault(map_unit, []).append(
            (component_pct, _drainage_label(row.get("drainage")), component)
        )
    return rows


def _mix_payload(mix_pct: dict) -> list:
    """Sort a drainage mix by share, then by standard drainage order."""

    def sort_key(item):
        name, pct = item
        rank = DRAINAGE_ORDER.index(name) if name in DRAINAGE_ORDER else len(DRAINAGE_ORDER)
        return (-pct, rank)

    return [
        {"class": name, "pct": round(pct, 1)}
        for name, pct in sorted(mix_pct.items(), key=sort_key)
    ]


def load_drainage_profiles(
    ctx: GrowerContext,
    soil_horizons: Optional[pd.DataFrame],
    soil_types: Optional[dict],
) -> dict:
    """
    Area-weighted drainage composition per field and for the whole farm.

    Each component is weighted by the share of its map unit inside the field
    (polygon area) and by that component's percentage within the map unit.
    Horizon counts and row order are deliberately ignored: they over-count
    components with many thin horizons and made every Iowa field look poorly
    drained simply because its first SSURGO row was a poorly drained component.

    Returns a dict keyed by field_id plus "__all__" with:
        mix: [{"class": str, "pct": float}, ...]
        dominant: str
        dominant_share: float
        index: float (0-1, higher is better drained)
        poor_share: float (0-1, poorly + very poorly only)
        dominant_soil: str
        area: float
    """
    profiles = {}
    if not soil_types:
        return profiles

    component_rows = _drainage_component_rows(soil_horizons)

    for field_id, collection in soil_types.items():
        fid = str(field_id)
        features = collection.get("features") or []
        unit_share = {}
        unit_area = {}
        polygon_fallback = {}

        for feature in features:
            props = feature.get("properties") or {}
            map_unit = str(props.get("mukey") or "")
            try:
                share = float(props.get("share"))
            except (TypeError, ValueError):
                share = 0.0
            area = _geometry_area(feature.get("geometry"))

            if share > 0 and map_unit:
                unit_share[map_unit] = unit_share.get(map_unit, 0.0) + share
            if area > 0 and map_unit:
                unit_area[map_unit] = unit_area.get(map_unit, 0.0) + area
            if share > 0:
                drainage = _drainage_label(props.get("drain"))
                polygon_fallback[drainage] = polygon_fallback.get(drainage, 0.0) + share

        mix = {}
        component_mix = {}
        total = 0.0

        for map_unit, share in unit_share.items():
            components = component_rows.get(fid, {}).get(map_unit) or []
            if not components:
                continue
            pct_sum = sum(item[0] for item in components) or 1.0
            for component_pct, drainage, component in components:
                weight = share * (component_pct / pct_sum)
                mix[drainage] = mix.get(drainage, 0.0) + weight
                component_mix[component] = component_mix.get(component, 0.0) + weight
                total += weight

        if total <= 0:
            for drainage, share in polygon_fallback.items():
                mix[drainage] = mix.get(drainage, 0.0) + share
                total += share

        if total <= 0:
            continue

        mix_pct = {name: value / total * 100.0 for name, value in mix.items()}
        dominant = max(
            mix_pct.items(),
            key=lambda item: (
                item[1],
                # On an exact tie, prefer the more limiting class.
                DRAINAGE_ORDER.index(item[0])
                if item[0] in DRAINAGE_ORDER
                else len(DRAINAGE_ORDER),
            ),
        )[0]
        dominant_soil = (
            max(component_mix.items(), key=lambda item: item[1])[0]
            if component_mix
            else ""
        )
        index = sum(
            pct / 100.0 * DRAINAGE_SCORE.get(name, 0.5)
            for name, pct in mix_pct.items()
        )
        poor_share = sum(
            pct for name, pct in mix_pct.items() if name in POOR_DRAINAGE_CLASSES
        ) / 100.0

        profiles[fid] = {
            "mix": _mix_payload(mix_pct),
            "dominant": dominant,
            "dominant_share": round(mix_pct[dominant], 1),
            "index": round(index, 3),
            "poor_share": round(min(1.0, poor_share), 3),
            "dominant_soil": dominant_soil,
            "area": sum(unit_area.values()),
        }

    # Farm-level profile: weight each field by its polygon area, not equally.
    farm_fields = [
        str(field["field_id"]) for field in ctx.fields
        if str(field["field_id"]) in profiles
    ]
    if farm_fields:
        area_total = sum(profiles[fid].get("area") or 0.0 for fid in farm_fields)
        weights = {
            fid: ((profiles[fid].get("area") or 0.0) / area_total
                  if area_total > 0 else 1.0 / len(farm_fields))
            for fid in farm_fields
        }
        farm_mix = {}
        farm_soil = {}
        for fid in farm_fields:
            weight = weights[fid]
            for item in profiles[fid]["mix"]:
                farm_mix[item["class"]] = farm_mix.get(item["class"], 0.0) + item["pct"] * weight
            dominant_soil = profiles[fid].get("dominant_soil")
            if dominant_soil:
                farm_soil[dominant_soil] = farm_soil.get(dominant_soil, 0.0) + weight

        mix_total = sum(farm_mix.values()) or 1.0
        mix_pct = {name: value / mix_total * 100.0 for name, value in farm_mix.items()}
        dominant = max(mix_pct.items(), key=lambda item: item[1])[0]
        index = sum(
            pct / 100.0 * DRAINAGE_SCORE.get(name, 0.5)
            for name, pct in mix_pct.items()
        )
        poor_share = sum(
            pct for name, pct in mix_pct.items() if name in POOR_DRAINAGE_CLASSES
        ) / 100.0

        profiles["__all__"] = {
            "mix": _mix_payload(mix_pct),
            "dominant": dominant,
            "dominant_share": round(mix_pct[dominant], 1),
            "index": round(index, 3),
            "poor_share": round(min(1.0, poor_share), 3),
            "dominant_soil": (
                max(farm_soil.items(), key=lambda item: item[1])[0]
                if farm_soil
                else ""
            ),
            "area": area_total,
        }

    logger.debug(
        f"Built area-weighted drainage profiles for {len(profiles)} fields/farm "
        f"({ctx.grower_slug}/{ctx.farm_slug})"
    )
    return profiles


def apply_drainage_profiles(
    soil_data: Optional[dict], profiles: Optional[dict]
) -> Optional[dict]:
    """Overlay corrected drainage fields on the farm summary rows."""
    if not soil_data or not profiles:
        return soil_data

    enriched = {}
    for field_id, row in soil_data.items():
        profile = profiles.get(str(field_id))
        if not profile or not isinstance(row, dict):
            enriched[field_id] = row
            continue
        updated = dict(row)
        updated["drainage_class"] = profile["dominant"]
        updated["drainage_index"] = profile["index"]
        updated["drainage_poor_share"] = profile["poor_share"]
        updated["drainage_dominant_share"] = profile["dominant_share"]
        enriched[field_id] = updated
    return enriched
