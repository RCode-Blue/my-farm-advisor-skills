# Row Crop Dashboard Info

## Overview

The Row Crop Intelligence Data Dashboard answers: **"Where is field variability coming from, and which fields need attention first?"**

This dashboard is built for growers managing multiple fields, showing field-to-field differences in soil properties, weather performance, vegetation health, and agronomic risk.

## Datasets

### Primary Sources

| Dataset | Source | Coverage | Use |
|---|---|---|---|
| Soil | USDA SSURGO / SDA | Per-field map units | Soil health, texture, drainage, pH, OM, CEC |
| Weather | NASA POWER or NOAA | Growing-season 2021–2025 | Precipitation, GDD, temperature anomalies |
| NDVI | Sentinel-2 / Landsat | Seasonal 2021–2025 | Vegetation variability, early-season stress |
| Rotation | USDA CDL | Crop history 2021–2025 | Rotation diversity, next-crop outlook |
| Boundaries | OSM + field surveys | Per-field polygons | Geospatial reference |

**Note:** Soil retrieval date is not currently stored in `metadata.json`. All data is 2021–2025 observed; 2026 imagery is available but not scored (focus is 2027 planning).

## Dashboard Explanation

### Interactive Panels

1. **NDVI Variability** (Exploratory #1)
   - Shows how much greenness differs by field and season
   - Highlights early-season stress or lagged maturity

2. **Weather & Performance** (Exploratory #2)
   - Precipitation, GDD, temperature vs field outcomes
   - Region-aware units (°F for US, °C for future AU)

3. **Field Map** (Geospatial)
   - Choropleth colored by Soil Health Score or Risk Index
   - GeoJSON inline; no external tiles or tokens

4. **Soil Comparison** (Soil/Sustainability)
   - SSURGO properties: OM, CEC, texture, drainage, AWS, pH
   - Shows which fields have soil constraints

5. **Scores & Rankings** (Interpretive)
   - **Soil Health Score:** OM + CEC + AWC + drainage + pH + erosion → 0–100 (higher = better)
   - **Field Risk Index:** NDVI stress + weather anomaly + poor drainage + erosion + rotation irregularity → 0–100 (higher = needs attention)
   - Both are within-grower relative ranks, not absolute grades

### Narrative

Auto-generated interpretation explains:
- Top 2–3 fields with highest risk
- Common constraints (drainage, pH, compaction risk)
- Opportunities (high-OM fields suitable for high-value crops)

## Interpretation

### What the scores mean

- **Soil Health Score:** Survey-based measure of soil productivity potential. High score = good OM, drainage, and nutrient-holding capacity. Does not replace 2027 soil sampling.
- **Field Risk Index:** Composite of observed stress (NDVI, weather) and inherent constraints (drainage, erosion). Scores are **relative** — the highest-risk field in one grower may be lower-risk than the lowest in another.

### How to use it

1. Check which fields rank highest on the Risk Index
2. Verify with field scouting and local knowledge
3. Use Soil Health Score to match fields to crop potential
4. Plan sampling, drainage, or conservation practices for low-scoring fields
5. This is **decision support, not a substitution** for agronomic advice

## AI Usage

This dashboard was built by Claude (Anthropic) with user direction. All data sources and logic are cited. No proprietary AI models are embedded; all figures are deterministic from input tables.

## Scope: US-Focused, Future AU Expansion

**Current:** Iowa, Illinois, Nebraska demonstration. Region-aware abstractions (season windows, GDD units, soil sources) are in place.

**Future:** Australian sugarcane and broadacre farms using SLGA and ANSIS datasets. AU labels and hemisphere-specific logic are deferred.

**Not in scope:** Cross-grower benchmarking, real-time satellite ingestion, machine-learning yield prediction.
