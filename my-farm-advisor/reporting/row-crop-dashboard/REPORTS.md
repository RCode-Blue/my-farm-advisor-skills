# 📊 Sample Reports — View Locally

Three sample dashboards have been generated and are available in the `reports/` folder.

**All reports are gitignored** (see `.gitignore`) — they won't be committed to the repository.

## 🌐 How to View

### **Option 1: Direct File View (Easiest)**

The reports are located in this folder:
```
/home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/
```

**To view, copy one of these paths into your browser address bar:**

```
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_ia-grower_20261206_044043.html
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_il-grower_20261206_044044.html
file:///home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard/reports/row-crop-dashboard_ne-grower_20261206_044044.html
```

### **Option 2: Flask Server**

```bash
cd /home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime/data-pipeline
python src/dashboard.py
```

Then open: `http://localhost:5000/admin`

## 📋 Available Reports

| Region | Filename | Size |
|--------|----------|------|
| Iowa | `row-crop-dashboard_ia-grower_20261206_044043.html` | 76 KB |
| Illinois | `row-crop-dashboard_il-grower_20261206_044044.html` | 74 KB |
| Nebraska | `row-crop-dashboard_ne-grower_20261206_044044.html` | 99 KB |

Each report includes:
- ✅ NDVI Variability (heatmap + bars)
- ✅ Climate Context (precip, GDD, heat)
- ✅ Field Map (Risk ⇄ Soil toggle)
- ✅ Soil Comparison (components + texture)
- ✅ Score tables + field cards
- ✅ 100% offline, fully self-contained

## 📖 Documentation

For how to interpret the dashboards, see:
- `docs/USER_GUIDE.md` — Comprehensive guide
- `QUICK_START.md` — Getting started
- `PHASE_5_SUMMARY.md` — What's new in Phase 5

## 🔧 Regenerating Reports

To create new reports for other growers or update existing ones:

```bash
cd /home/coder/workspace/main-checkout/my-farm-advisor/reporting/row-crop-dashboard
export DATA_PIPELINE_DATA_ROOT=/home/coder/my-farm-advisor-runtime/data-pipeline

# Option 1: CLI
python src/build_dashboard.py --grower ia-grower --output reports/

# Option 2: Python
python src/export.py

# Option 3: Flask server (interactive)
python src/dashboard.py
# Then use admin panel at http://localhost:5000/admin
```

## ✅ Git Status

Reports are **not tracked by git** (see `.gitignore`):
```
reports/
*.html
!templates/*.html
```

This means:
- ✅ Reports stay in your workspace
- ✅ You can view them locally anytime
- ✅ They won't clutter the repository
- ✅ They won't cause merge conflicts
- ✅ Each developer can generate their own

---

**Status**: ✅ All 3 sample reports ready to view locally in `reports/` folder
