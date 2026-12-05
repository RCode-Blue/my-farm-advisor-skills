# Local Instructions

## Purpose

This folder owns grower-level Row Crop Intelligence dashboards: interactive Plotly HTML showing field variability in soil, weather, vegetation, and risk.

## Safe edit scope

Edits should stay in this folder and its children unless the user explicitly asks for a broader skill change. Do not change parent `../INDEX.md`, sibling reporting skills, or root policy from a subskill task unless explicitly requested.

## Read nearby docs first

Read `README.md` first. Then read `ROW_CROP_DASHBOARD_INFO.md` for dataset, dashboard, and interpretation guidance. If design or logic questions arise, check `GUIDE.md`.

## Read parent context

For routing and repo policy, read `../AGENTS.md` and `../../../AGENTS.md`.

## Local validation

After structural or Python changes, run a syntax check and import smoke test from the repository root:

```bash
python -m py_compile my-farm-advisor/reporting/row-crop-dashboard/src/*.py
```

Then run full repo validation:

```bash
./scripts/validate.sh
```

## Local-delta-only reminder

This nested AGENTS.md only records instructions that differ from the parent or root files. Do not duplicate root-wide asset, vendor, or validation policy here except this pointer to `../../../AGENTS.md`.
