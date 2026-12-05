# Row Crop Intelligence Data Dashboard

**Purpose:** Generate grower-level decision-support dashboards showing field variability, soil conditions, weather performance, and risk ranking.

**Usage:**

```bash
python src/build_dashboard.py --grower <grower-slug>
```

**Inputs:**
- Runtime farm metadata (`farm.json`)
- Derived NDVI, weather, and soil tables (2021–2025)
- Field boundaries and soil-type GeoJSON

**Outputs:**
- Self-contained HTML dashboard with interactive Plotly figures
- Soil Health Score and Field Risk Index (within-grower relative)
- Interpretation narrative

**Limitations:**
- Soil data is USDA SSURGO survey data, not current soil testing
- Scores are relative rankings, not absolute grades
- 2026 crop history is unavailable; outputs are framed for 2027 planning
- No cross-grower comparison
- Australia support deferred to future work

**Dependencies:**
- `plotly==7.2.0`
- Python 3.8+
