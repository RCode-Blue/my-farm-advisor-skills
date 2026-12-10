# Row Crop Dashboard Provenance

## Skill Authorship

- **Author:** Clayton Young / Superior Byte Works, LLC
- **Repo:** RCode-Blue/my-farm-advisor-skills (fork of borealBytes/my-farm-advisor-skills)
- **License:** Apache-2.0
- **Created:** 2026-12-05
- **Status:** Scaffolding Phase 1; implementation ongoing

## Design and Specification

The dashboard design responds to a university capstone project specification:

> *Row Crop Intelligence Data Dashboard: Assess field-level variability in soil health, vegetation stress, and weather performance to guide grower management priorities. Deliverables: Plotly/D3-based interactive dashboard (≥2 exploratory visuals, ≥1 geospatial map, ≥1 weather visual, ≥1 soil metric), written interpretation, grower-reusable skill.*

**Source Document:** `/tmp/opencode/uploads/.../Ricky L - FINAL PROJECT_ Row Crop Intelligence Data Dashboard.docx.md` (university assignment spec)

**Acceptance Date:** 2026-11-28 (plan review with user)

## Data Sources and Provenance

### SSURGO Soil Data
- **Source:** USDA NRCS Soil Data Access (SDA)
- **Tool:** `ssurgo-soil/GUIDE.md` (existing skill)
- **Retrieval:** Dynamic via `download_soil.py` (country-routed)
- **Coverage:** Contiguous US (Iowa, Illinois, Nebraska demo); future AU via SLGA
- **Note:** Retrieval date not currently stored; survey data updates slowly

### Weather Data
- **Source:** NASA POWER or NOAA
- **Coverage:** Growing-season 2021–2025 for demo fields
- **Spatial:** County-level aggregates to field summaries
- **Units:** Precipitation (mm), GDD (°C, base 10 °C), temperature (°C)

### NDVI and Imagery
- **Source:** Sentinel-2, Landsat (via existing imagery skills)
- **Coverage:** Seasonal 2021–2025
- **Resolution:** Per-field derived summaries (not full scene archiving)

### Rotation and CDL
- **Source:** USDA CDL (Cropland Data Layer)
- **Coverage:** 2021–2025 (2026 returns HTTP 404)
- **Use:** Crop history, rotation diversity, next-crop outlook

### Field Boundaries and Metadata
- **Source:** OSM + field surveys; farm.json
- **Format:** GeoJSON, JSON
- **Attributes:** Location, grower, farm, state, country, crop

## Data Pipeline Integration

The dashboard reads outputs from `data-pipeline/src/scripts/run_farm_pipeline.py`:

```bash
python src/scripts/run_farm_pipeline.py --grower <slug> --farm <farm-slug>
```

This produces:
- `growers/<grower>/farms/<farm>/fields/<field>/soil/*.csv`, `*.geojson`
- `growers/<grower>/farms/<farm>/derived/tables/*weather*.csv`, `*cdl*.csv`
- `growers/<grower>/farms/<farm>/fields/<field>/derived/summaries/ndvi_*.json`

The dashboard skill does **not** invoke the pipeline; it assumes these outputs exist. If missing, panels degrade gracefully.

## Demo Growers

| Grower | Farm | Fields | Region | Crop | Status |
|---|---|---|---|---|---|
| `ia-grower` | `ia-grower-iowa` | 10 | Iowa, US | Corn/Soybean | Primary demo |
| `il-grower` | `il-grower-illinois` | 10 | Illinois, US | Corn/Soybean | Reusability test |
| `ne-grower` | `ne-grower-buffalo` | 10 | Nebraska, US | Corn/Soybean | Reusability test |
| `au-bd-grower` | `au-bd-bundaberg` | 26 | Queensland, AU | Sugarcane | Future scope |
| `au-qld-grower` | `au-qld-farm` | 11 | Queensland, AU | Mixed | Future scope (metadata stale) |

**Data Availability:**
- Weather / CDL / NDVI: 2021–2025
- 2026 weather available through 2026-12-03; 2026 CDL returns 404; 2026 imagery available
- 2026 crop history unavailable → dashboard frames as 2027 planning support

## AI and Generative Disclosure

This skill was written by Claude (Anthropic) with user direction and review:

1. **User:** Provided the capstone spec, farm data, project constraints, naming conventions, repo structure
2. **Claude:** Scaffolded the skill, wrote interface contracts, drafted docs
3. **Implementation:** Ongoing in Phases 2–6 (pending user confirmation after Phase 1)

All logic, data sources, and design decisions are cited in this document and in-code docstrings. No proprietary ML models are embedded. The skill produces deterministic output from input tables.

## Dependencies

- `plotly==7.2.0` (Python package, offline HTML rendering)
- Python 3.8+
- `data-pipeline` runtime outputs (not bundled; read-only)

No external APIs, tokens, or network calls at render time.

## Limitations and Future Work

### Current Scope
- US-focused (Iowa, Illinois, Nebraska)
- Corn/soybean rotation dominant
- 2021–2025 observed data; 2027 planning framing
- Within-grower relative scoring (no cross-grower benchmarking)
- Survey-based soil data (not 2027 soil sampling)

### Out of Scope (Phase 1)
- Full Australia support (AU labels, hemisphere-specific logic deferred)
- Real-time satellite ingestion
- Machine-learning yield prediction
- Automated soil/weather downloads inside the dashboard

### Future Work
- Expand to other crops (cotton, wheat, sugarcane)
- AU-specific narratives and soil sources (SLGA, ANSIS)
- Cross-grower benchmarking (optional grower cohort views)
- Integration with seasonal forecast models

## Repository Integration

- **Skill Root:** `my-farm-advisor/reporting/row-crop-dashboard/`
- **Branch:** `final-project-dashboard` (from `final-assignment`)
- **PR Target:** `main`
- **Submission Deadline:** 2026-12-18 11:59 PM PT
- **Deliverables:** GitHub PR link, functional dashboard (runtime only), README.md, ROW_CROP_DASHBOARD_INFO.md

## Validation and Deployment

- Repository validation: `./scripts/validate.sh` (all skills and manifests)
- Skill-local validation: `python -m py_compile src/*.py`
- Runtime installer: `data-pipeline/scripts/install.sh` (stages skill source for runtime)
- No data or generated HTML committed to Git
