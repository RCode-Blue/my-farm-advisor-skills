#!/bin/bash
# Launch Flask development server for Row Crop Intelligence Dashboard

set -e

# Check environment
if [ -z "$DATA_PIPELINE_DATA_ROOT" ]; then
    echo "ERROR: DATA_PIPELINE_DATA_ROOT not set"
    echo "Set it before running:"
    echo "  export DATA_PIPELINE_DATA_ROOT=/path/to/my-farm-advisor-runtime"
    exit 1
fi

# Check data directory exists
DATA_DIR="$DATA_PIPELINE_DATA_ROOT/data-pipeline"
if [ ! -d "$DATA_DIR" ]; then
    echo "ERROR: Data directory not found: $DATA_DIR"
    exit 1
fi

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_DIR="$( dirname "$SCRIPT_DIR" )"

# Virtual environment (optional)
VENV_DIR="${DATA_PIPELINE_DATA_ROOT}/data-pipeline/.venv"
if [ -d "$VENV_DIR" ]; then
    echo "Activating virtual environment..."
    source "$VENV_DIR/bin/activate"
fi

# Check requirements
echo "Checking dependencies..."
python -c "import flask, plotly, pandas" 2>/dev/null || {
    echo "Installing dependencies..."
    pip install -q -r "$PROJECT_DIR/requirements.txt"
}

# Start server
echo ""
echo "=========================================="
echo "Row Crop Intelligence Dashboard"
echo "=========================================="
echo "Data root: $DATA_DIR"
echo "Server: http://localhost:5000"
echo "Admin panel: http://localhost:5000/admin"
echo ""
echo "Press Ctrl+C to stop"
echo "=========================================="
echo ""

cd "$PROJECT_DIR"
python -m flask --app src.dashboard run --host 0.0.0.0 --port 5000 --reload
