# AI Usage

This record covers the final-project deliverable for the Nebraska Buffalo County
farm, built with the `row-crop-dashboard` skill. A general skill-level AI usage
note also appears in [`ROW_CROP_DASHBOARD_INFO.md`](ROW_CROP_DASHBOARD_INFO.md#ai-usage).

## Tools

- **AI coding assistant in OpenCode**, working in the repository under user
  direction. The Nebraska final-dashboard work used DeepSeek V4.1 Flash (Free);
  earlier scaffolding sessions used Claude.
- **No generative model runs inside the dashboard.** Every number, table, and
  figure is computed deterministically from the input tables, Landsat rasters,
  NASA POWER records, and SSURGO soil data.

## What the assistant did

- **Data audit and analysis code.** Wrote the trajectory extraction that clips
  each Landsat scene to field boundaries, masks QA-cloud pixels, and computes a
  per-field p95 NDVI per overpass. Added linear interpolation of mid-July
  (DOY 200) NDVI for each field-year.
- **Story building.** Implemented `build_ne_story` and the supporting narrative
  code in `brief.py` / `farm_stories.py`, including the lag rule (soybean field
  lags when mid-July NDVI is more than 0.15 below the non-lag-year soybean mean).
- **Figures and layout.** Built the five-season canopy envelope with the 2022
  overlay, the 2022 field-timing chart, the four KPI tiles
  (confidence → urgency → timing → action), and the 1.35fr:1fr chart/tile grid.
- **Live weather tile.** Added the NASA POWER current-season heat-day lookup
  with caching and a graceful fallback to the 2022 precedent.
- **Static previews.** Wrote `scripts/embed_figure_fallbacks.mjs` to render and
  embed PNG previews of all nine figures so the HTML renders without JavaScript;
  Plotly removes the previews when it runs normally.
- **Debugging.** Fixed Python indentation/syntax errors, tile text wrapping and
  icon overlap, chart annotation placement, and the fallback-embedding pipeline.
- **Verification support.** Ran `py_compile`, `scripts/validate.sh`, and
  headless-browser screenshots for each layout change.
- **Documentation.** Drafted the deliverable README and this AI usage record.

## Claims reviewed and rejected

- **Old Nebraska "2025 soybean crash" story.** Rejected: it compared pooled
  NDVI across different fields, dates, and crop mixes. 2025 was the wettest
  year and peak canopy was among the highest, not the lowest.
- **"Corn vs soybean" framing of the secondary chart.** Reframed after review:
  the data show a field-specific timing divergence, not a corn-vs-soybean
  verdict. The chart now states that heat was farm-wide while the lag was not.
- **Heat as the sole cause of the lag.** Rejected: 2022 heat was farm-wide
  (14 of 20 days >32 °C in DOY 185–204), but ne-r8 and ne-r9 lagged while ne-r2
  stayed on pace. The cause is unknown without planting, irrigation, and variety
  records.
- **Soil gradient as an explanation.** Rejected: all ten fields are well-drained
  Holdrege/Hord/Coly/Hobbs soils with uniform available water capacity.
- **Ranking fields on peak NDVI.** Rejected: NDVI saturates near peak
  (0.906–0.918), so small peak differences are not yield signals.

## What was kept after verification

- Per-overpass, field-clipped, QA-masked Landsat p95 NDVI on shared dates.
- Stable peak canopy (0.906–0.918 across 2021–2025).
- 2022 mid-July lag: ne-r8 0.461 and ne-r9 0.524 vs soybean baseline 0.803;
  ne-r2 0.699; corn mean 0.890.
- Heat window DOY 185–204 with 14 of 20 days above 32 °C; 2022 season total
  68 days above 32 °C.
- Uniform well-drained soils and the ne-r7 early green-up flag (0.52 in 2021,
  0.46 in 2024 vs ~0.20 baseline), flagged for field confirmation rather than
  claimed as fact.

## Human role

The user set the narrative choice (Option 3, scouting heuristic), specified the
headline/subheader and KPI order, set the heat threshold (>32 °C) and Apr–Sep
season window, challenged the evidentiary support for the corn-vs-soybean
comparison, directed the chart reframing, and reviewed the results. The
assistant did not invent data, planting/irrigation/yield records, or yield
recommendations. The user is responsible for final verification and submission.
