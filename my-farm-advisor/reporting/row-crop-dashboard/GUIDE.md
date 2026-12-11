# Row Crop Dashboard Guide

## Purpose and Story

**Question:** "Where is field variability coming from, and which fields need attention first?"

The Row Crop Intelligence Data Dashboard answers this by:

1. **Mapping field-level soil properties** (SSURGO) to understand baseline potential and constraints
2. **Comparing NDVI and weather performance** across seasons to spot stress and anomalies
3. **Scoring fields** on soil health and agronomic risk relative to the grower's portfolio
4. **Providing rankings** so the grower knows which fields to scout, sample, or address first

## Data Flow

```
grower/farms/<farm>/fields/<field>/
├── soil/ssurgo_soil_types.geojson     → field map
├── soil/ssurgo_summary.csv            → SSURGO constraint & suitability inputs
├── derived/summaries/ndvi_*.json      → NDVI variability
└── <farm>/derived/tables/*.csv        → weather, rotation
     ↓
[load_grower_context, load_soil, load_ndvi, load_weather, load_rotation, load_geojson]
     ↓
[compute_soil_health, compute_risk_index, compute_soil_constraints]
     ↓
[fig_ndvi_variability, fig_weather_performance, fig_field_map, fig_soil_comparison, fig_constraint_heatmap]
     ↓
[render] → row-crop-dashboard.html (self-contained, offline)
```

## Implementation Phases

### Phase 1: Scaffold (DONE)
- Branch `final-project-dashboard` from `final-assignment`
- Create module stubs with interface contracts
- Install `plotly==7.2.0`
- Write doc skeletons

### Phase 2: Data Loading
- `regions.py`: derive season windows, GDD units, soil sources from metadata
- `data_loader.py`: implement load_grower_context, load_weather, load_ndvi, load_soil, load_rotation, load_geojson
- Handle missing tables gracefully (None + log reason, never download)

### Phase 3: Scoring (DONE)
- `constraints.py`: transparent SSURGO constraint profile (no composite score)
  - Each indicator rated Adequate / Watch / Constraint against documented thresholds
  - Primary limiting factor uses a fixed triage order, not weights
  - Sampling priority is a triage heuristic derived from constraint counts
- `scores.py`: SSURGO Suitability (custom) index (OM + CEC + AWC + drainage + pH + erosion → 0–100)
  - Weights: OM 30%, AWC 20%, CEC 15%, drainage 15%, pH 10%, erosion 10%
  - Within-grower percentile normalization; zero-variance fields → 0.5 neutral
  - Raw component values included for transparency
  - Clearly labelled custom/relative; not Cornell CASH or a validated soil-health index
- `scores.py`: Field Risk Index (NDVI crop-aware gap + drainage + erosion + rotation diversity → 0–100)
  - Weights: NDVI mean 35%, NDVI peak 15%, drainage 20%, erosion 15%, rotation diversity 15%
  - Within-grower percentile normalization; weather is context-only (marked with `context_uniform` flag)
  - Includes confidence flags: `ndvi_confidence` = "low" if <3 seasons per crop, else "adequate"
  - Rotation diversity component: `1.0 - alternation_rate`; not a verdict on continuous corn (explicitly documented)

### Phase 4: Figures
- `figures.py`: NDVI variability (exploratory #1)
- `figures.py`: Weather + performance (exploratory #2)
- `figures.py`: Field map (GeoJSON choropleth, inline, no tiles)
- `figures.py`: Soil comparison (OM, CEC, texture, drainage, AWS, pH)

### Phase 5: Rendering & Narrative
- `template.py`: assemble HTML with Plotly figures, scores, breakdowns
- `brief.py`: rule-based grower field brief (headline, KPIs, actions) for the
  default grower layout (`--layout trends`); uses threshold flags, drainage mix,
  and raw NDVI only, never the custom suitability or risk composites
- Auto-generated narrative explaining top-risk fields, constraints, opportunities
- Target < ~15 MB

### Phase 6: Docs & Validation
- Complete `ROW_CROP_DASHBOARD_INFO.md`
- Validate on `ia-grower`, `il-grower`, `ne-grower`
- Audit: no "farm" in UI labels, no hardcoded grower/state/crop/year
- Open PR to `main`

## Design Decisions

### No Downloads Inside the Dashboard

The skill **reads** runtime outputs only. If a table is missing, that panel is skipped with a message. Users must run the pipeline to get soil, weather, or imagery data.

Rationale:
- Keeps the skill fast and reproducible
- Prevents network/auth surprises at runtime
- Makes the skill's dependencies explicit (data-pipeline runs first)

### Transparent Soil Reporting, Not a Bespoke Health Score

**SSURGO Soil Constraints** (OM, AWC, CEC, pH, drainage, erosion)
- Indicator-by-indicator threshold ratings with raw values
- Primary limiting factor and sampling priority are documented triage rules
- No arbitrary weights or composite index

**SSURGO Suitability (custom)** (OM, CEC, AWC, drainage, pH, erosion)
- Survey-based, relative within grower
- Retained as a quick screen but clearly labelled custom/non-standard

**Field Risk Index** (NDVI stress, weather, drainage, erosion, rotation)
- Blends observed stress with inherent constraints
- Guides management attention

All carry explicit caveats: relative, not absolute, not a substitute for agronomic advice.

### Why Not a Weighted "Soil Health" Composite

The earlier custom index used fixed weights (OM 30%, AWC 20%, etc.) with no
external citation. That is a design choice, not a validated standard. For a
metric that must be defensible to agronomists or regulators, the dashboard now:

1. Reports each indicator against documented thresholds.
2. Labels the custom index clearly as a relative screen.
3. Uses the constraint profile to prioritize fields for lab sampling rather than
   inventing a soil-health score.

### Region-Aware, No Hardcoding

Season windows, soil sources, and hemisphere labels (all units metric; GDD in °C) all come from `farm.json` and field metadata via `regions.py`.

Rationale:
- Supports US now, AU in the future, without rewrites
- Future-proofs against new growers, states, countries

### Offline HTML, GeoJSON Inline

No external map tiles, no tokens, no network calls at render time.

Rationale:
- Fully reproducible and shareable
- Faster than tile-based maps
- Works offline and in restricted networks

### Observed Years 2021–2025 Only

2026 weather is available; 2026 crop history and imagery are not. Outputs frame as **2027 planning support**, not 2026 planting advice.

Rationale:
- Honestly represents what the data provides
- Prevents misinterpretation as real-time guidance

## Available Inputs

All inputs come from the runtime data pipeline. Per field:

- `soil/ssurgo_*.csv`, `soil/ssurgo_*.geojson` → texture, drainage, OM, CEC, pH, AWS, erosion
- `derived/summaries/ndvi_*.json` → seasonal NDVI, anomalies
- `derived/tables/*weather*.csv` → precipitation, GDD, temperature (2021–2025)
- CDL-derived rotation tables → crop history, next-crop outlook
- Field boundary GeoJSON and farm.json → location, metadata

If a source is missing, the corresponding panel is omitted with a clear reason in the dashboard.

## Validation Checklist

- [ ] CLI `--help` works
- [ ] All modules import without error
- [ ] `ia-grower` builds dashboard (all 10 fields)
- [ ] `il-grower` and `ne-grower` validate reusability
- [ ] No "farm" in UI labels (only "field", "grower")
- [ ] No hardcoded grower, farm, state, crop, or year (all from metadata)
- [ ] HTML renders offline, no failed network calls
- [ ] HTML < ~15 MB
- [ ] `git status` shows no data, HTML, or report artifacts
- [ ] `./scripts/validate.sh` passes
- [ ] PR opens to `main` with link in submission

## References

- Farm Intelligence Reporting — existing field card patterns (see `../farm-intelligence-reporting/AGENTS.md` in parent index)
- [SSURGO Soil Guide](../../soil/ssurgo-soil/GUIDE.md) — soil data sourcing
- [Crop Strategy Guide](../../strategy/crop-strategy/GUIDE.md) — recommendation framing
- Plotly docs: https://plotly.com/python/
