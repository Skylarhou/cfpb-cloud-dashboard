#!/usr/bin/env bash
set -euo pipefail

cd "$HOME/cfpb-etl"

exec 9>"$HOME/cfpb-etl/data/anomaly/pipeline_refresh.lock"
flock -n 9 || {
    echo "Another refresh pipeline is running"
    exit 1
}

"$HOME/cfpb-etl/.venv/bin/python" "$HOME/cfpb-anomaly/anomaly_detection.py" --output-dir "$HOME/cfpb-etl/data/anomaly/pipeline_refresh"

"$HOME/cfpb-etl/.venv/bin/python" "$HOME/cfpb-etl/scripts/import_anomaly_refresh.py"

echo "Refresh pipeline completed successfully"
