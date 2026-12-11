# 📊 Sample Reports — View Locally

Three sample dashboards are generated into the `reports/` folder.

**All reports are gitignored** (see `.gitignore`) — they stay in your workspace and
are never committed to the repository.

Each report is a **single self-contained HTML file**: Plotly.js and all styling are
inlined, and GeoJSON is embedded, so the dashboard works with **no internet
connection**.

## 🌐 How to View

### **Option 1: Direct File View (Easiest)**

Reports live in:
```
/home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/
```

Paste one of these into your browser address bar:

```
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_ia-grower_20261211_034106.html
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_il-grower_20261211_034112.html
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_ne-grower_20261211_034118.html
```

### **Option 2: Flask Server**

```bash
cd /home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime
python src/dashboard.py
```

Then open: `http://localhost:5000/admin`

(The Flask app requires Flask installed; the static HTML reports above do not.)

## 📋 Available Reports

| Region | Filename | Size |
|--------|----------|------|
| Iowa | `row-crop-dashboard_ia-grower_20261211_034106.html` | 5.2 MB |
| Illinois | `row-crop-dashboard_il-grower_20261211_034112.html` | 5.0 MB |
| Nebraska | `row-crop-dashboard_ne-grower_20261211_034118.html` | 5.0 MB |

Sizes are larger than the old exports because the full Plotly.js bundle is now
inlined (this is what makes the reports truly offline).

All three reports use the default **grower brief layout** (`--layout trends`):
a one-screen page with a headline, the Trends + KPIs card (canopy line, four
KPI tiles, rainfall bars), and a prioritized action list. The drainage evidence,
field detail, soil data, score tables, and methods move into a collapsible
appendix that is appended when printed. `--layout standard` produces the
detail-first view, and `--layout brief` keeps the previous brief variant.

Each report includes:
- ✅ Dashboard Overview (data-driven summary + top-risk field; standard layout only)
- ✅ Top Risk Fields, Soil Constraint Priorities, Custom Suitability Opportunities, Next Steps, Limitations
- ✅ NDVI Variability (heatmap + crop-adjusted bars)
- ✅ Climate Context (precip, GDD, heat) — farm-level, context only
- ✅ Field Map (offline geo map, Risk ⇄ SSURGO Suitability toggle)
- ✅ SSURGO Suitability (custom) stacked component bars per field
- ✅ SSURGO Soil Constraints (field × indicator threshold heatmap, primary limiting factor, sampling priority)
- ✅ USDA Soil Texture Triangle (12-class pastel triangle, root-zone / control-section weighted aggregate by field, zoom, optional horizon overlay with hover callouts)
- ✅ SSURGO Soil Detail (per-field summary, series/metric soil-type map, soil-pit depth profile, horizon table, restrictions, CSV download)
- ✅ Score tables for SSURGO Suitability (custom) and Field Risk
- ✅ 100% offline, fully self-contained

## 🔧 Regenerating Reports

```bash
cd /home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/src
source /home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/activate
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime

# Build one grower into reports/ (output filename is timestamped)
python build_dashboard.py --grower ia-grower --out ../reports/ia-grower.html
python build_dashboard.py --grower il-grower --out ../reports/il-grower.html
python build_dashboard.py --grower ne-grower --out ../reports/ne-grower.html

# Or batch-export all growers
python ../scripts/export_all_growers.py \
  --data-root /home/coder/my-farm-advisor-runtime/data-pipeline \
  --output ../reports
```

Notes:
- `DATA_PIPELINE_DATA_ROOT` should point at the runtime root that contains
  `data-pipeline/` (the builder appends `data-pipeline`).
- `--out` is used to choose the destination folder; the builder adds a timestamp
  to the filename.

## 📖 Documentation

- `docs/USER_GUIDE.md` — how to interpret each figure
- `QUICK_START.md` — running the server and building reports
- `PHASE_5_SUMMARY.md` — Phase 5 deliverables

## ✅ Git Status

Reports are **not tracked by git** (see `.gitignore`):
```
reports/
*.html
!templates/*.html
```

---

**Status**: ✅ All 3 sample reports regenerated, offline, with texture triangle and SSURGO soil detail.
