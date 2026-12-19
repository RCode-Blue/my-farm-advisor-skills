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

3. **Field Map** (Geospatial, left 50% column)
   - One combined dropdown: field metrics (story layer, SSURGO Suitability,
     Field Risk Index) and soil attributes (series, texture, drainage, clay,
     silt, sand, organic matter, pH, AWC, CEC)
   - Right 50% column is a scrollable panel matched to the map height:
     Climate Context (single combined chart: precipitation line, GDD bars,
     heat-day bars) on top with NDVI Variability stacked below it
   - A full-width Field Details panel sits below the 50/50 row; click a field
     to populate it (soil summary, depth profile, horizon table, restrictions,
     CSV)
   - GeoJSON inline plus an embedded satellite backdrop; no external requests or tokens at view time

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

### Iowa demo interpretation

The Iowa grower brief tells a wet-year and drainage story:

- 2024 and 2025 were the two wettest seasons (826 and 725 mm) versus a ~515 mm average for 2021–2023.
- Nine of ten fields are dominated by poorly drained SSURGO components; poor-drained share ranges from 37% (ia-r1-1, the only well-drained field) to 80% (ia-r1-2).
- Weather is farm-wide (NASA POWER returns one value for all fields), so it cannot explain field-to-field differences.
- Within 2024, Landsat overpass dates match across fields, so a corn-only peak-canopy ranking is a valid screening comparison (ia-r1-20 lowest at 0.581; ia-r1-1 highest at 0.635).

The brief does **not** claim year-over-year canopy loss. Every field swapped crop between 2023 and 2024, and scene counts and date windows differ by year, so cross-year NDVI change measures rotation and compositing rather than wetness. There is no yield, harvest, as-applied, or profit data for this grower, so the dashboard makes no economic claims.

## AI Usage

This dashboard was built with an AI coding assistant in OpenCode under user direction. The Iowa rework used DeepSeek V4.1 Flash Free; earlier scaffolding used Claude. All figures are deterministic from input tables and rasters; no generative model runs inside the dashboard.

**What the assistant did**

- Wrote and refactored the Python pipeline (`data_loader.py`, `figures.py`, `brief.py`, `farm_stories.py`, `build_dashboard.py`, `template.py`).
- Ran a read-only data audit of the Iowa farm: field geometry, weather provenance, SSURGO drainage composition, rotation history, and per-scene NDVI.
- Iterated on figures and layout, including a side-by-side prototype for the secondary chart.
- Drafted documentation and this AI usage record.
- Ran verification: `py_compile`, `validate.sh`, numeric cross-checks against source CSVs and rasters, and rendered screenshots of both variants.

**Claims reviewed and rejected**

- **Cross-year canopy decline:** rejected. All fields rotated between 2023 and 2024, so the apparent drop is a rotation artifact.
- **Composite NDVI slide (0.48 → 0.31):** rejected. Scene counts and date windows differ by year (5–16 scenes, March–November).
- **“Wet 2024 canopy loss” on poorly drained fields:** rejected. 2024 peak canopy is not low for those fields; ia-r1-2 had its highest year.
- **Per-field weather differences:** rejected. All ten fields share numerically identical NASA POWER records.

**What was kept**

- Rainfall totals and the wet-year shift (826 / 725 mm vs ~515 mm).
- SSURGO poorly drained share and dominant drainage class per field.
- A same-year, same-sensor 2024 corn peak-canopy ranking, labelled as screening evidence.

**Human role**

The user set the scope (Iowa only), approved the replacement story, chose the evaluation format, and is responsible for the final selection and submission. The assistant did not acquire new data, invent values, or make yield or economic claims.


## Scope: US-Focused, Future AU Expansion

**Current:** Iowa, Illinois, Nebraska demonstration. Region-aware abstractions (season windows, GDD units, soil sources) are in place.

**Future:** Australian sugarcane and broadacre farms using SLGA and ANSIS datasets. AU labels and hemisphere-specific logic are deferred.

**Not in scope:** Cross-grower benchmarking, real-time satellite ingestion, machine-learning yield prediction.
