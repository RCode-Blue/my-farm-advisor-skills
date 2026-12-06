#!/bin/bash
# Validate Python syntax and imports for row-crop-dashboard skill

set -e

SKILL_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "${SKILL_ROOT}/../../../../" && pwd)"

echo "=== Row Crop Dashboard Validation ==="
echo "Skill root: $SKILL_ROOT"
echo ""

# Check Python syntax
echo "Checking Python syntax..."
python3 -m py_compile "${SKILL_ROOT}/src"/*.py && echo "✓ All Python files compile" || exit 1

echo ""
echo "=== Phase 3: Scoring Module ==="
echo "Testing data loading and scoring on all demo growers..."

cd "${REPO_ROOT}"
source /home/coder/my-farm-advisor-runtime/data-pipeline/.venv/bin/activate

python3 << 'PYTEST'
import sys
from pathlib import Path

# Add skill to path
skill_path = Path.cwd() / 'my-farm-advisor/reporting/row-crop-dashboard/src'
sys.path.insert(0, str(skill_path))

from data_loader import load_grower_context, load_weather, load_ndvi, load_soil, load_rotation
from scores import compute_soil_health, compute_risk_index

data_root = Path('/home/coder/my-farm-advisor-runtime/data-pipeline')
test_growers = ['ia-grower', 'il-grower', 'ne-grower']

print("Testing all growers:")
for grower in test_growers:
    ctx = load_grower_context(grower, data_root)
    
    weather = load_weather(ctx)
    ndvi = load_ndvi(ctx)
    soil = load_soil(ctx)
    rotation = load_rotation(ctx)
    
    soil_scores = compute_soil_health(ctx.fields, soil)
    risk_scores = compute_risk_index(ctx.fields, weather, ndvi, soil, rotation)
    
    if soil_scores is None or risk_scores is None:
        print(f"✗ {grower}: scoring failed")
        sys.exit(1)
    
    if len(soil_scores) != len(ctx.fields) or len(risk_scores) != len(ctx.fields):
        print(f"✗ {grower}: field count mismatch")
        sys.exit(1)
    
    # Check score ranges
    soil_min, soil_max = soil_scores['soil_health_score'].min(), soil_scores['soil_health_score'].max()
    risk_min, risk_max = risk_scores['risk_score'].min(), risk_scores['risk_score'].max()
    
    if not (0 <= soil_min <= 100 and 0 <= soil_max <= 100):
        print(f"✗ {grower}: soil scores out of range [{soil_min:.1f}, {soil_max:.1f}]")
        sys.exit(1)
    
    if not (0 <= risk_min <= 100 and 0 <= risk_max <= 100):
        print(f"✗ {grower}: risk scores out of range [{risk_min:.1f}, {risk_max:.1f}]")
        sys.exit(1)
    
    print(f"✓ {grower}: {len(soil_scores)} fields scored (soil: [{soil_min:.1f}, {soil_max:.1f}], risk: [{risk_min:.1f}, {risk_max:.1f}])")

print("\n✓ All validation checks passed")
PYTEST

echo ""
echo "=== Validation Complete ==="
