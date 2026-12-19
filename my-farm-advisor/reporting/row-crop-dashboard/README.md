# Row Crop Intelligence Data Dashboard

**Purpose:** Generate grower-level decision-support dashboards showing field variability, soil conditions, weather performance, and risk ranking.

**Current Status:** Phase 5 Complete (Production Ready) ✓

---

## Quick Start

### View Interactive Dashboard

```bash
# Set environment
export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime

# Start web server
./scripts/run_server.sh

# Open browser
http://localhost:5000/admin
```

Then:
1. Select a grower from the list
2. Click **"View Dashboard"**
3. Explore the interactive figures, the SSURGO soil-constraint and detail cards, scores, and narrative

### Build Dashboard via CLI

```bash
# Single grower
python src/build_dashboard.py --grower ia-grower --verbose

# Custom output
python src/build_dashboard.py --grower il-grower --out /tmp/report.html

# Grower brief (default): headline, Trends + KPIs, actions; detail in an appendix
python src/build_dashboard.py --grower ia-grower

# Detail-first analyst view
python src/build_dashboard.py --grower ia-grower --layout standard

# Batch export all growers
python scripts/export_all_growers.py --data-root /path/to/data-pipeline --skip-errors
```

### Share Static HTML

Exported dashboards are **fully self-contained** (no network required):

```bash
# Download from admin panel or CLI export
# → Saved as row-crop-dashboard_<grower>_<timestamp>.html

# Share via email, USB drive, or cloud storage
# Open in any browser (online or offline)
```

---

## Iowa Demo — Wet-Year + Drainage Story

The Iowa grower brief is a verified example of the grower-level dashboard. It answers one
question in about 15 seconds: **are the fields exposed to the recent wet years, and where
should drainage work start?**

- **Headline:** “9 of 10 fields sit on poorly drained soils — and 2024–25 were your wettest
  years on record (826 and 725 mm vs ~515 mm before).”
- **KPIs:** 826 mm (2024) · +260 mm wet-year shift · 9 of 10 drainage-constrained · 80%
  worst field (ia-r1-2).
- **Main chart:** poorly drained share by field, sorted, with a 65% priority line.
- **Actions:** walk tile lines on ia-r1-2, ia-r1-20, ia-r1-4; scout ia-r1-21 and ia-r1-5
  first in wet springs; benchmark against ia-r1-1.
- **Detail:** per-field soil, NDVI, climate, map, and methods in the appendix.

The brief deliberately does **not** claim year-over-year canopy loss. Every field swapped
crop between 2023 and 2024 and scene windows differ by year, so cross-year NDVI change
measures rotation and compositing, not wetness.

### Build it

```bash
cd my-farm-advisor/reporting/row-crop-dashboard

# Default: rainfall as the secondary chart
python3 src/build_dashboard.py \
  --grower ia-grower \
  --data-root /home/coder/my-farm-advisor-runtime \
  --out /tmp/iowa/dashboard.html

# Prototype switch: 2024 peak canopy (corn only) as the secondary chart
python3 src/build_dashboard.py \
  --grower ia-grower \
  --data-root /home/coder/my-farm-advisor-runtime \
  --canopy-variant peak2024 \
  --out /tmp/iowa/dashboard-peak.html
```

The exporter writes `row-crop-dashboard_ia-grower_<timestamp>.html` in the output
directory. The file is self-contained and works offline.

**Evaluation build:** both variants plus a side-by-side board and per-field reference live in
`workspace/final-assignment/reports/iowa-dashboard/`.

### Inputs and dependencies

- SSURGO soil survey (horizons, map units, drainage)
- NASA POWER daily weather (farm-uniform; one grid cell for all fields)
- Landsat and Sentinel-2 NDVI scenes plus per-year composites
- USDA CDL rotation
- Python packages in `requirements.txt` (`pandas`, `numpy`, `plotly`, `rasterio`, `Pillow`)
- At build time, a satellite basemap for the farm extent is fetched from Esri
  World Imagery (OpenStreetMap fallback) and cached under
  `~/.cache/row-crop-dashboard/basemap/tiles`. The stitched JPEG is embedded in
  the HTML, so viewing still requires no network. Set `ROW_CROP_BASEMAP=0` to
  skip the backdrop.

---

## Features

### **Dashboard Components**

1. **Field Map** (geospatial, left 50% column)
   - Interactive map with one combined dropdown: field-metric layers (story
     layer, SSURGO Suitability, Field Risk Index) plus soil-attribute layers
     (soil series, texture, drainage, clay, silt, sand, organic matter, pH,
     AWC, CEC)
   - Hover for details

2. **Climate Context** (right 50% column, top; scrollable panel matched to map height)
   - Single combined chart: precipitation line, GDD bars, heat-day bars
   - Farm-level weather backdrop

3. **NDVI Variability** (right 50% column, below Climate Context)
   - Field×year heatmap of growing-season composite means (not crop-adjusted)
   - Identify stress and anomalies; compare fields within a season, not across years

   **Field Details** (full width, below the 50/50 row)
   - Click a field on the map to load its SSURGO soil summary, depth profile,
     horizon table, restrictions, and CSV

4. **SSURGO Suitability (custom)**
   - Stacked components: OM, AWC, CEC, drainage, pH, erosion
   - Clearly labelled custom relative screen, not a validated soil-health score

5. **SSURGO Soil Constraints** (full width)
   - Field × indicator heatmap of documented threshold ratings
   - Primary limiting factor and sampling priority per field

6. **USDA Soil Texture Triangle** (full width)
   - Canonical 12-class pastel triangle
   - Field averages + per-field horizon dropdown

### **Scoring System**

- **SSURGO Suitability (custom, 0–100, within-grower percentile)**
  - Components: OM (30%), AWC (20%), CEC (15%), drainage (15%), pH (10%), erosion (10%)
  - Not Cornell CASH and not a validated soil-health score
  
- **Field Risk Index** (0–100, within-grower percentile)
  - Components: NDVI mean (35%), peak (15%), drainage (20%), erosion (15%), rotation (15%)

- **SSURGO Soil Constraints** (no composite score)
  - Each indicator rated Adequate / Watch / Constraint against documented thresholds
  - Primary limiting factor and sampling priority are transparent triage rules

Both scored indices include raw components, percentile ranks, and confidence flags.

### **Admin Features**

- Grower list with metadata (name, region, farm count)
- Report year selector (2025, 2024, 2023)
- Export format options (HTML interactive, PDF printable)
- Section toggles (maps, scores, narrative)
- Real-time status feedback

### **Export & Sharing**

- Download as self-contained HTML
- No external dependencies (100% offline)
- ~5 MB per grower (email-friendly)
- Print to PDF via browser
- Shareable via email, USB, cloud storage

---

## Inputs

- Runtime farm metadata (`farm.json`, `fields.json`)
- Soil data: SSURGO summary CSVs + GeoJSON
- NDVI data: seasonal summaries (2021–2025)
- Weather data: precipitation, GDD, heat days
- Rotation data: CDL-derived crop history
- Field boundaries: GeoJSON

**Data Sources:**
- Soil: USDA SSURGO survey
- Imagery: Sentinel-2 & Landsat (satellite-derived NDVI)
- Weather: NASA POWER
- Boundaries: USDA CSB or OpenStreetMap

---

## Outputs

- **Interactive HTML dashboard** (all figures, scores, narrative)
- **Score tables** (SSURGO Suitability custom index, Risk Index with components)
- **Transparent constraint profile** (no composite weighting)
- **Narrative blocks** (top-risk fields, opportunities, next steps)
- **Export-ready static HTML** (self-contained for sharing)

**Limitations:**
- Soil data is USDA SSURGO survey (20+ years old; not current testing)
- Scores are within-grower relative rankings (not absolute grades)
- 2026 crop history unavailable; outputs frame as 2027 planning support
- No cross-grower comparison (privacy)
- Australia support deferred to future work

---

## Usage

### Web Interface

```
http://your-dashboard-server/admin
├─ /api/growers                 → list available growers
├─ /dashboard/<grower>          → interactive HTML
├─ /api/dashboard/<grower>      → JSON (Plotly + scores)
└─ /api/export (POST)           → trigger export + download
```

### Command Line

```bash
# Help
python src/build_dashboard.py --help

# Single grower
python src/build_dashboard.py --grower ia-grower

# Batch export
python scripts/export_all_growers.py \
  --data-root /path/to/data-pipeline \
  --growers ia-grower il-grower ne-grower \
  --output /tmp/reports
```

### Docker (Optional)

```bash
docker build -t row-crop-dashboard .
docker run -e DATA_PIPELINE_DATA_ROOT=/data \
  -p 5000:5000 \
  row-crop-dashboard
```

---

## Documentation

| Document | Purpose |
|----------|---------|
| [AI_USAGE.md](AI_USAGE.md) | How AI tools were used on the final Nebraska dashboard, verified claims, and human role |
| [USER_GUIDE.md](docs/USER_GUIDE.md) | End-user manual (how to interpret, take action) |
| [PHASE_5_SUMMARY.md](PHASE_5_SUMMARY.md) | Deliverables, features, deployment |
| [PHASE_5_COMPLETE.md](PHASE_5_COMPLETE.md) | Sign-off, validation results |
| [GUIDE.md](GUIDE.md) | Architecture, data flow, design decisions |
| [AGENTS.md](AGENTS.md) | Local routing instructions |

---

## Dependencies

```
plotly==7.2.0          # Interactive figures
Flask==2.3.3           # Web framework
pandas==2.0.3          # Data manipulation
numpy==1.24.3          # Numerical computing
Werkzeug==2.3.7        # WSGI utilities
rasterio==1.5.2        # Landsat scene statistics (field-clipped NDVI)
```

Install:
```bash
pip install -r requirements.txt
```

---

## Production Deployment

### Quick Start (Development)

```bash
export DATA_PIPELINE_DATA_ROOT=/path/to/runtime
./scripts/run_server.sh
# → http://localhost:5000/admin
```

### Production (Gunicorn + Nginx)

```bash
# 1. Install Gunicorn
pip install gunicorn

# 2. Set environment
export DATA_PIPELINE_DATA_ROOT=/path/to/runtime

# 3. Start Gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 --timeout 300 src.dashboard:app

# 4. Configure Nginx reverse proxy (see PHASE_5_SUMMARY.md for example)
```

### Environment

```bash
DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime
  → Required for all scripts and Flask app
  → Points to data-pipeline runtime root
  → Set before starting server or running CLI
```

---

## Project Structure

```
row-crop-dashboard/
├── src/
│   ├── dashboard.py          ← Flask web app
│   ├── build_dashboard.py    ← CLI build entry point
│   ├── template.py           ← HTML rendering
│   ├── export.py             ← Export to static HTML
│   ├── figures.py            ← Plotly figure builders
│   ├── scores.py             ← Scoring algorithms
│   ├── data_loader.py        ← Data loading
│   └── regions.py            ← Region configuration
├── templates/
│   ├── admin.html            ← Admin panel UI
│   └── error.html            ← Error pages
├── scripts/
│   ├── run_server.sh         ← Flask launcher
│   └── export_all_growers.py ← Batch export
├── reports/                  ← Sample pre-rendered dashboards
└── docs/
    ├── USER_GUIDE.md         ← End-user manual
    ├── PHASE_5_SUMMARY.md    ← Phase 5 deliverables
    └── PHASE_5_COMPLETE.md   ← Sign-off & validation
```

---

## Workflow Example

**Scenario:** IA grower planning 2027 season

1. **Admin opens admin panel** → `http://dashboard/admin`
2. **Selects "ia-grower"** → clicks "View Dashboard"
3. **Explores figures:**
   - NDVI shows field 3 had low 2024 NDVI (drought)
   - Risk map shows field 3 in red (high risk)
   - Soil map shows field 3 moderate OM (yellow)
4. **Reviews narrative:**
   - Top risk: field 3 (NDVI stress + drainage)
   - Opportunity: field 7 (low OM; plan cover crop)
5. **Clicks "Export"** → downloads static HTML
6. **Shares with agronomist** (email attachment)
7. **Agronomist opens offline** → all figures interactive, no network needed
8. **Plans field visit** → field scouting, soil testing

---

## Testing

```bash
# Syntax check
python -m py_compile src/*.py

# Import smoke test
python -c "from src import dashboard, export; print('OK')"

# Start Flask app
export DATA_PIPELINE_DATA_ROOT=/path/to/runtime
python -m flask --app src.dashboard run

# CLI build
python src/build_dashboard.py --grower ia-grower --verbose

# Batch export
python scripts/export_all_growers.py --data-root /path/to/data-pipeline
```

---

## Validation Checklist

- [x] All 4 figures integrated and rendering
- [x] Responsive layout (desktop + mobile)
- [x] Admin panel functional
- [x] Export workflow tested
- [x] CLI build script working
- [x] Offline-capable (no external dependencies)
- [x] Error handling in place
- [x] Documentation complete
- [x] User guide comprehensive
- [x] Ready for production deployment

---

## FAQ

**Q: How do I access the dashboard?**  
A: Visit `http://your-server/admin` and select a grower, or download a pre-generated HTML file.

**Q: Can I use it offline?**  
A: Yes! Exported HTML files are 100% self-contained. No network required.

**Q: Can I share dashboards?**  
A: Yes. Export to HTML and email, share via USB, or upload to cloud storage.

**Q: What if a field is missing?**  
A: Contact your advisor to add the field. The next dashboard rebuild will include it.

**Q: How often is data updated?**  
A: Dashboards rebuild on-demand. Underlying data (soil, weather, satellite) refreshes annually.

**Q: Can I export to PDF?**  
A: Yes! Click the "Export PDF" button or use browser Print → Save as PDF.

For more questions, see [USER_GUIDE.md](docs/USER_GUIDE.md).

---

## License & Attribution

Apache-2.0 | Superior Byte Works LLC / borealBytes

---

## Support

- **User questions?** See [USER_GUIDE.md](docs/USER_GUIDE.md)
- **Developer questions?** See [GUIDE.md](GUIDE.md) and [PHASE_5_SUMMARY.md](PHASE_5_SUMMARY.md)
- **Deployment help?** See deployment guide in PHASE_5_SUMMARY.md
- **Bugs or feature requests?** Contact your farm advisor or IT support

---

**Last Updated:** December 6, 2026  
**Version:** 1.0 (Phase 5 Production Ready)
