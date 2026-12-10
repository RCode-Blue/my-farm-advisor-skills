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
   - Metric units throughout (mm, cm, °C, cmol(+)/kg, g/cm³)

3. **Field Map** (Geospatial)
   - Choropleth colored by SSURGO Suitability (custom) or Risk Index
   - GeoJSON inline; no external tiles or tokens

4. **SSURGO Suitability (custom)** (Soil/Sustainability)
   - SSURGO properties: OM, CEC, texture, drainage, AWS, pH
   - Custom relative index, clearly labelled as non-standard

5. **SSURGO Soil Constraints** (Transparent)
   - Field × indicator heatmap of documented threshold ratings
   - Primary limiting factor and sampling priority per field
   - No weights or composite score

6. **Scores & Rankings** (Interpretive)
   - **SSURGO Suitability (custom):** 0–100 scale (higher = better relative suitability)
     - Components: Organic matter (30%), Available water capacity (20%), CEC (15%), drainage (15%), pH suitability (10%), erosion risk (10%)
     - Method: Within-grower percentile rank (1st field = 100, last = 0); zero-variance fields = 50
     - Raw component values included for transparency
     - **Not Cornell CASH and not a validated soil-health score**
   - **Field Risk Index:** 0–100 scale (higher = needs management attention)
     - Components: NDVI mean gap vs crop peers (35%), NDVI peak (15%), drainage class (20%), erosion risk (15%), rotation diversity gap (15%)
     - Method: Within-grower percentile rank; zero-variance fields = 50
     - Weather is marked as context-only (uniform across demo fields, not weighted into score)
     - Confidence flags: `ndvi_confidence` = "low" if <3 seasons per crop, else "adequate"
   - Both scored indices are **relative within grower only**, not absolute grades or cross-grower comparisons
   - **SSURGO Soil Constraints** are not scored; each indicator is rated Adequate / Watch / Constraint against documented thresholds

### Narrative

Auto-generated interpretation explains:
- Top 2–3 fields with highest risk
- Common constraints (drainage, pH, compaction risk)
- Opportunities (high-OM fields suitable for high-value crops)

## Interpretation

### What the scores mean

- **SSURGO Suitability (custom):** Survey-based relative index of soil productivity potential. High score = good OM, drainage, and nutrient-holding capacity. Not Cornell CASH and does not replace 2027 soil sampling.
- **SSURGO Soil Constraints:** Each indicator rated against documented thresholds. A "Constraint" is a field to investigate, not a weighted verdict.
- **Field Risk Index:** Composite of observed stress (NDVI, weather) and inherent constraints (drainage, erosion). Scores are **relative** — the highest-risk field in one grower may be lower-risk than the lowest in another.

### How to use it

1. Check which fields rank highest on the Risk Index
2. Review the SSURGO soil-constraint heatmap and primary limiting factors
3. Verify with field scouting and local knowledge
4. Use the constraint profile and sampling priority to plan lab sampling
5. This is **decision support, not a substitution** for agronomic advice

### Important Caveats

#### SSURGO Suitability (custom)
- **Survey-based, not current soil testing:** Values come from SSURGO map units (USDA survey data). They are static and do not reflect recent tillage, amendments, or erosion.
- **Relative within grower only:** Scores are percentile ranks within your portfolio. A field scoring 60 is good *relative to your other fields*, not an absolute grade.
- **Not Cornell CASH:** CASH requires lab-measured indicators and cannot be derived from SSURGO.
- **Does not replace 2027 soil sampling:** Use this to prioritize which fields to sample; actual testing is required for fertilizer recommendations.

#### SSURGO Soil Constraints
- **Survey estimates, not lab measurements:** Threshold ratings are a triage aid, not a validated soil-health index.
- **Primary limiting factor uses a fixed tie-break order:** drainage, organic matter, available water, pH, erosion, CEC, bulk density. This is a documented rule, not a scientific weighting.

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
