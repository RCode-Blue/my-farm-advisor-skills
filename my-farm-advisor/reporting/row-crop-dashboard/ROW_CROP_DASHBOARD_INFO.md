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
   - **Soil Health Score:** 0–100 scale (higher = better soil productivity)
     - Components: Organic matter (30%), Available water capacity (20%), CEC (15%), drainage (15%), pH suitability (10%), erosion risk (10%)
     - Method: Within-grower percentile rank (1st field = 100, last = 0); zero-variance fields = 50
     - Raw component values included for transparency
   - **Field Risk Index:** 0–100 scale (higher = needs management attention)
     - Components: NDVI mean gap vs crop peers (35%), NDVI peak (15%), drainage class (20%), erosion risk (15%), rotation diversity gap (15%)
     - Method: Within-grower percentile rank; zero-variance fields = 50
     - Weather is marked as context-only (uniform across demo fields, not weighted into score)
     - Confidence flags: `ndvi_confidence` = "low" if <3 seasons per crop, else "adequate"
   - Both are **relative within grower only**, not absolute grades or cross-grower comparisons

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

### Important Caveats

#### Soil Health Score
- **Survey-based, not current soil testing:** Scores come from SSURGO map units (USDA survey data). They are static and do not reflect recent tillage, amendments, or erosion.
- **Relative within grower only:** Scores are percentile ranks within your portfolio. A field scoring 60 is good *relative to your other fields*, not an absolute grade.
- **Does not replace 2027 soil sampling:** Use this to prioritize which fields to sample; actual testing is required for fertilizer recommendations.

#### Field Risk Index
- **NDVI confidence:** When a crop appears in fewer than 3 seasons, that crop's NDVI contribution is flagged as "low-confidence." Use it for context, not as a definitive stress signal.
- **Rotation diversity is not a verdict:** This score includes a "rotation diversity gap" (1 − alternation_rate) measuring how uniform your crop sequence is. This is a data point, not a judgment. Continuous corn and strict corn/soybean rotation are both legitimate systems; the score just quantifies rotation uniformity.
- **Weather is context-only:** In the demo data, weather is uniform across all fields (same lat/lon cell), so precipitation, GDD, and temperature are shown as farm-level context, not field-level risk drivers.
- **Drainage ordinal:** Drainage class (Well → Somewhat poorly → Poorly) is derived from SSURGO soil survey. It may differ from field observations; local knowledge overrides.

## AI Usage

This dashboard was built by Claude (Anthropic) with user direction. All data sources and logic are cited. No proprietary AI models are embedded; all figures are deterministic from input tables.

## Scope: US-Focused, Future AU Expansion

**Current:** Iowa, Illinois, Nebraska demonstration. Region-aware abstractions (season windows, GDD units, soil sources) are in place.

**Future:** Australian sugarcane and broadacre farms using SLGA and ANSIS datasets. AU labels and hemisphere-specific logic are deferred.

**Not in scope:** Cross-grower benchmarking, real-time satellite ingestion, machine-learning yield prediction.
