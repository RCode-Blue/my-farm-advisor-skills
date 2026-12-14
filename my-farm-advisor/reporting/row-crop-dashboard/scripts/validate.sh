#!/bin/bash
# Validate Python syntax and imports for row-crop-dashboard skill

set -e

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "${SKILL_ROOT}/../.." && pwd)"

echo "=== Row Crop Dashboard Validation ==="
echo "Skill root: $SKILL_ROOT"
echo ""

# Check Python syntax
echo "Checking Python syntax..."
python3 -m py_compile "${SKILL_ROOT}/src"/*.py && echo "✓ All Python files compile" || exit 1

echo ""
echo "=== Phase 3+4: Scoring & Figures ==="
echo "Testing data loading, scoring, and figure generation on all demo growers..."

cd "${SKILL_ROOT}"
source /home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/activate

DASHBOARD_SRC="${SKILL_ROOT}/src" python3 << 'PYTEST'
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ['DASHBOARD_SRC'])

from data_loader import (
    load_grower_context, load_weather, load_ndvi, load_soil, load_rotation,
    load_field_boundaries, load_soil_texture, load_soil_horizons,
    load_soil_restrictions, load_soil_types
)
from scores import compute_suitability_index, compute_risk_index
from constraints import compute_soil_constraints, STATUS_LABEL, CONSTRAINT
from figures import (
    fig_ndvi_variability, fig_climate_context, fig_field_map, fig_soil_comparison,
    fig_texture_triangle, fig_constraint_heatmap, _ndvi_year_matrix
)

data_root = Path('/home/coder/my-farm-advisor-runtime/data-pipeline')
test_growers = ['ia-grower', 'il-grower', 'ne-grower']

print("Testing all growers:\n")
for grower in test_growers:
    print(f"{'='*60}")
    print(f"{grower.upper()}")
    print(f"{'='*60}")
    
    ctx = load_grower_context(grower, data_root)
    
    # Load all data
    weather = load_weather(ctx)
    ndvi = load_ndvi(ctx)
    soil = load_soil(ctx)
    rotation = load_rotation(ctx)
    boundaries = load_field_boundaries(ctx)
    texture = load_soil_texture(ctx)
    
    # Compute scores
    soil_scores = compute_suitability_index(ctx.fields, soil, rotation)
    risk_scores = compute_risk_index(ctx.fields, weather, ndvi, soil, rotation)
    constraints = compute_soil_constraints(ctx.fields, soil)
    
    if soil_scores is None or risk_scores is None:
        print(f"✗ {grower}: scoring failed")
        sys.exit(1)
    if constraints is None or len(constraints) != len(ctx.fields):
        print(f"✗ {grower}: constraint profiling failed")
        sys.exit(1)
    
    if len(soil_scores) != len(ctx.fields) or len(risk_scores) != len(ctx.fields):
        print(f"✗ {grower}: field count mismatch")
        sys.exit(1)

    valid_status = set(STATUS_LABEL)
    for col in ["om_status", "awc_status", "cec_status", "ph_status",
                "drainage_status", "erosion_status"]:
        bad = set(constraints[col]) - valid_status
        if bad:
            print(f"✗ {grower}: invalid {col} values {bad}")
            sys.exit(1)
    if constraints["sampling_priority"].tolist() != list(range(1, len(constraints) + 1)):
        print(f"✗ {grower}: sampling priorities are not 1..N")
        sys.exit(1)
    
    # Check score ranges
    soil_min, soil_max = soil_scores['suitability_score'].min(), soil_scores['suitability_score'].max()
    risk_min, risk_max = risk_scores['risk_score'].min(), risk_scores['risk_score'].max()
    
    if not (0 <= soil_min <= 100 and 0 <= soil_max <= 100):
        print(f"✗ {grower}: suitability scores out of range [{soil_min:.1f}, {soil_max:.1f}]")
        sys.exit(1)
    
    if not (0 <= risk_min <= 100 and 0 <= risk_max <= 100):
        print(f"✗ {grower}: risk scores out of range [{risk_min:.1f}, {risk_max:.1f}]")
        sys.exit(1)
    
    print(f"✓ Scores: soil [{soil_min:.1f}, {soil_max:.1f}], risk [{risk_min:.1f}, {risk_max:.1f}]")
    
    # Build figures
    from regions import get_region
    region = get_region(ctx.farm_metadata)
    
    ndvi_matrix = _ndvi_year_matrix(ctx, ndvi)
    
    figs = []
    fig1 = fig_ndvi_variability(ctx.fields, ndvi, ndvi_matrix, region)
    if fig1:
        figs.append(("NDVI Variability", fig1))
        json_str = fig1.to_json()
        if 'http' in json_str.lower() or 'tile' in json_str.lower():
            print(f"✗ NDVI figure contains URLs")
            sys.exit(1)
        print(f"✓ Fig 1 (NDVI): {len(json_str)//1024} KB")
    else:
        print(f"⚠ Fig 1 (NDVI): skipped (no data)")
    
    fig2 = fig_climate_context(ctx.fields, weather, region)
    if fig2:
        figs.append(("Climate Context", fig2))
        json_str = fig2.to_json()
        if 'http' in json_str.lower() or 'tile' in json_str.lower():
            print(f"✗ Climate figure contains URLs")
            sys.exit(1)
        print(f"✓ Fig 2 (Climate): {len(json_str)//1024} KB")
    else:
        print(f"⚠ Fig 2 (Climate): skipped (no data)")
    
    fig3 = fig_field_map(ctx.fields, boundaries, soil_scores, risk_scores, region)
    if fig3:
        figs.append(("Field Map", fig3))
        json_str = fig3.to_json()
        if 'tile' in json_str.lower() or 'token' in json_str.lower():
            print(f"✗ Map figure contains tile URLs or tokens")
            sys.exit(1)
        print(f"✓ Fig 3 (Map): {len(json_str)//1024} KB (GeoJSON inline, no tiles)")
    else:
        print(f"⚠ Fig 3 (Map): skipped (no boundaries)")
    
    fig4 = fig_soil_comparison(ctx.fields, soil_scores)
    if fig4:
        figs.append(("Soil Comparison", fig4))
        json_str = fig4.to_json()
        if 'http' in json_str.lower():
            print(f"✗ Soil figure contains URLs")
            sys.exit(1)
        print(f"✓ Fig 4 (Soil bars): {len(json_str)//1024} KB")
    else:
        print(f"⚠ Fig 4 (Soil bars): skipped (no data)")

    fig_constraints = fig_constraint_heatmap(constraints)
    if fig_constraints:
        figs.append(("Soil Constraints", fig_constraints))
        json_str = fig_constraints.to_json()
        if 'http' in json_str.lower():
            print(f"✗ Constraint figure contains URLs")
            sys.exit(1)
        print(f"✓ Fig 5 (Constraints): {len(json_str)//1024} KB "
              f"({len(constraints)} fields × 6 indicators)")
    else:
        print(f"✗ Constraint heatmap missing")
        sys.exit(1)

    horizons = load_soil_horizons(ctx)
    fig_texture = fig_texture_triangle(soil_scores, texture, horizons)
    if fig_texture:
        figs.append(("Texture Triangle", fig_texture))
        json_str = fig_texture.to_json()
        if 'http' in json_str.lower():
            print(f"✗ Texture figure contains URLs")
            sys.exit(1)
        detail = fig_texture.layout.meta.get("textureDetail", {})
        windows = detail.get("windows", [])
        if len(windows) != 3 or not detail.get("all", {}).get("root"):
            print(f"✗ Texture depth aggregates missing")
            sys.exit(1)
        print(f"✓ Fig 6 (Texture): {len(json_str)//1024} KB "
              f"(12 USDA classes, {len(windows)} depth windows)")
    else:
        print(f"⚠ Fig 6 (Texture): skipped (no data)")

    restrictions = load_soil_restrictions(ctx)
    soil_types = load_soil_types(ctx)
    if horizons is None or horizons.empty:
        print(f"✗ {grower}: no SSURGO horizon detail")
        sys.exit(1)
    if soil_types is None or not soil_types:
        print(f"✗ {grower}: no soil-type polygons")
        sys.exit(1)
    n_types = sum(len(fc['features']) for fc in soil_types.values())
    n_restrictions = 0 if restrictions is None else len(restrictions)
    print(f"✓ SSURGO detail: {len(horizons)} horizons, {n_types} polygons, {n_restrictions} restrictions")

    print(f"✓ {grower}: {len(figs)} figures generated\n")

# Previous brief variant (ia-grower)
from data_loader import load_drainage_profiles, apply_drainage_profiles
from brief import build_field_brief
from figures import fig_brief_season, fig_brief_drainage_mix, fig_brief_drainage_loss
from template import _build_field_brief_html, _build_soil_detail

print(f"{'='*60}\nFIELD BRIEF (ia-grower)\n{'='*60}")
ctx = load_grower_context('ia-grower', data_root)
horizons = load_soil_horizons(ctx)
profiles = load_drainage_profiles(ctx, horizons, load_soil_types(ctx))
soil = apply_drainage_profiles(load_soil(ctx), profiles)
rotation = load_rotation(ctx)
suit_scores = compute_suitability_index(ctx.fields, soil, rotation)
brief = build_field_brief(
    ctx, compute_soil_constraints(ctx.fields, soil), profiles,
    _ndvi_year_matrix(ctx, load_ndvi(ctx)), rotation, load_weather(ctx),
    suit_scores,
    ndvi_data=load_ndvi(ctx),
)
if brief is None or not brief.get("headline"):
    print("✗ Field brief missing")
    sys.exit(1)
if len(brief["kpis"]) != 4 or not 3 <= len(brief["actions"]) <= 5:
    print(f"✗ Brief size off: {len(brief['kpis'])} KPIs, {len(brief['actions'])} actions")
    sys.exit(1)
for action in brief["actions"]:
    missing = [k for k in ("icon", "title", "why", "priority") if not action.get(k)]
    if missing or action.get("priority") not in ("High", "Medium", "Low"):
        print(f"✗ Action {action.get('rank')} missing {missing} or bad priority")
        sys.exit(1)
figure_fns = [fig_brief_season]
if brief.get("drainage"):
    figure_fns.append(fig_brief_drainage_mix)
    figure_fns.append(fig_brief_drainage_loss)
for fn in figure_fns:
    fig = fn(brief)
    if fig is None or 'http' in fig.to_json().lower():
        print(f"✗ {fn.__name__} missing or contains URLs")
        sys.exit(1)
brief_html = _build_field_brief_html(brief).lower()
banned = [w for w in ("http://", "https://", "risk index", "suitability", "°f", " in/in") if w in brief_html]
if banned:
    print(f"✗ Brief HTML contains {banned}")
    sys.exit(1)
print(f"✓ Brief: \"{brief['headline']}\" | {len(brief['kpis'])} KPIs, {len(brief['actions'])} actions, 3 figures")

# Default grower layout: Trends + KPIs, checked on every demo grower
from figures import (
    fig_trends_canopy, fig_trends_rain,
    fig_ia_drainage_share, fig_ia_rainfall_trend,
    fig_il_field_water_risk, fig_ne_canopy_stability, fig_ne_crop_lag,
)
from farm_stories import get_farm_story
from template import _build_trends_html

print(f"{'='*60}\nGROWER LAYOUT (trends, all growers)\n{'='*60}")
for grower in test_growers:
    gctx = load_grower_context(grower, data_root)
    ghorizons = load_soil_horizons(gctx)
    gprofiles = load_drainage_profiles(gctx, ghorizons, load_soil_types(gctx))
    gsoil = apply_drainage_profiles(load_soil(gctx), gprofiles)
    grotation = load_rotation(gctx)
    gsuit = compute_suitability_index(gctx.fields, gsoil, grotation)
    gndvi = load_ndvi(gctx)
    gweather = load_weather(gctx)
    gconstraints = compute_soil_constraints(gctx.fields, gsoil)
    gbrief = build_field_brief(
        gctx, gconstraints, gprofiles,
        _ndvi_year_matrix(gctx, gndvi), grotation, gweather,
        gsuit,
        ndvi_data=gndvi,
    )
    gstory = get_farm_story(grower, gctx, gconstraints, gprofiles, gndvi, gweather)
    gtype = (gstory or {}).get("story_type")
    if gbrief is None or not gbrief.get("headline"):
        print(f"✗ {grower}: grower brief missing")
        sys.exit(1)
    if len(gbrief["kpis"]) != 4 or not 2 <= len(gbrief["actions"]) <= 5:
        print(f"✗ {grower}: brief size off: {len(gbrief['kpis'])} KPIs, "
              f"{len(gbrief['actions'])} actions")
        sys.exit(1)
    for action in gbrief["actions"]:
        missing = [k for k in ("icon", "title", "why", "priority") if not action.get(k)]
        if missing or action.get("priority") not in ("High", "Medium", "Low"):
            print(f"✗ {grower}: action {action.get('rank')} missing {missing} or bad priority")
            sys.exit(1)

    trends_html = _build_trends_html(gbrief)
    marks = [
        'class="trends-top"', 'trends-headline-card', 'fig-trends-canopy',
        'class="trends-tiles"', 'fig-trends-rain', 'class="brief-actions"',
    ]

    positions = [trends_html.find(m) for m in marks]
    if not all(p > 0 for p in positions) or positions != sorted(positions):
        print(f"✗ {grower}: trends layout order/containers wrong")
        sys.exit(1)
    banned = [w for w in ("http://", "https://", "risk index", "suitability", "°f", " in/in")
              if w in trends_html.lower()]
    if banned:
        print(f"✗ {grower}: trends layout contains {banned}")
        sys.exit(1)
    if gtype == "ia_drainage":
        figure_fns = [
            (fig_ia_drainage_share, gstory),
            (fig_ia_rainfall_trend, gstory),
        ]
    elif gtype == "ne_canopy_stability":
        figure_fns = [
            (fig_ne_canopy_stability, gstory),
            (fig_ne_crop_lag, gstory),
        ]
    elif gtype == "il_water_management":
        figure_fns = [
            (fig_trends_canopy, gbrief),
            (fig_il_field_water_risk, gstory),
        ]
    else:
        figure_fns = [
            (fig_trends_canopy, gbrief),
            (fig_trends_rain, gbrief),
        ]
    if gbrief.get("drainage"):
        figure_fns.append((fig_brief_drainage_mix, gbrief))
        figure_fns.append((fig_brief_drainage_loss, gbrief))
    for fn, arg in figure_fns:
        fig = fn(arg)
        if fig is None or 'http' in fig.to_json().lower():
            print(f"✗ {grower}: {fn.__name__} missing or contains URLs")
            sys.exit(1)
    print(f"✓ {grower}: {len(gbrief['kpis'])} KPI tiles, 2 card figures, "
          f"2 appendix figures, {len(gbrief['actions'])} actions | {gbrief['headline'][:58]}…")

# ---------------------------------------------------------------------------
# Soil detail must match the constraint table and use one drainage definition
# ---------------------------------------------------------------------------
print(f"{'='*60}\nSOIL VALUE CONSISTENCY (detail vs constraint table)\n{'='*60}")
POOR = ("Poorly drained", "Very poorly drained")
for grower in test_growers:
    sctx = load_grower_context(grower, data_root)
    shorizons = load_soil_horizons(sctx)
    stypes = load_soil_types(sctx)
    sprofiles = load_drainage_profiles(sctx, shorizons, stypes)
    srestrictions = load_soil_restrictions(sctx)
    ssoil = apply_drainage_profiles(load_soil(sctx), sprofiles)
    sconstraints = compute_soil_constraints(sctx.fields, ssoil)
    by_field = {row.field_id: row for row in sconstraints.itertuples()}
    detail = _build_soil_detail(
        sctx, shorizons, srestrictions, stypes, ssoil, sprofiles
    )

    for field in sctx.fields:
        fid = field["field_id"]
        summary = detail["summaries"][fid]
        row = by_field[fid]
        expected = {
            "om": None if row.om_pct is None else round(row.om_pct, 1),
            "ph": None if row.ph is None else round(row.ph, 2),
            "cec": None if row.cec is None else round(row.cec, 1),
            "awc": None if row.awc_cm is None else round(row.awc_cm, 1),
        }
        for key, value in expected.items():
            if summary.get(key) != value:
                print(f"✗ {grower}/{fid}: detail {key}={summary.get(key)} "
                      f"!= table {value}")
                sys.exit(1)

        mix = summary.get("drainage_mix") or []
        total_pct = sum(m["pct"] for m in mix)
        poor_pct = sum(m["pct"] for m in mix if m["class"] in POOR)
        strict = round(poor_pct / total_pct, 3) if total_pct > 0 else None
        if summary.get("drainage_poor_share") != strict:
            print(f"✗ {grower}/{fid}: poor share {summary.get('drainage_poor_share')} "
                  f"!= poorly + very poorly chips {strict}")
            sys.exit(1)

    if grower == "ne-grower":
        bad_ph = [row.field_id for row in sconstraints.itertuples()
                  if row.ph_status == CONSTRAINT]
        if bad_ph:
            print(f"✗ ne-grower: unexpected pH constraints {bad_ph}")
            sys.exit(1)

    print(f"✓ {grower}: {len(detail['order'])} fields aligned "
          f"(OM/pH 0–30 cm, AWC 0–200 cm, CEC profile mean, strict wet share)")

print("\n✓ All validation checks passed")
PYTEST

echo ""
echo "=== Validation Complete ==="
