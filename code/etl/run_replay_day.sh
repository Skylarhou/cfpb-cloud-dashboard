#!/usr/bin/env bash
set -euo pipefail

replay_day="${1:?Usage: bash run_replay_day.sh YYYY-MM-DD}"
project="$HOME/cfpb-etl"
python_bin="$project/.venv/bin/python"

"$python_bin" -c '
from datetime import date
import sys
value = sys.argv[1]
day = date.fromisoformat(value)
assert value == day.isoformat(), "Use YYYY-MM-DD"
assert date(2026, 10, 12) <= day <= date(2026, 10, 23), "Outside replay range"
' "$replay_day"

mkdir -p "$project/data/replay"
exec 9>"$project/data/replay/pipeline.lock"
flock -n 9 || {
    echo "Another replay pipeline is running"
    exit 1
}

raw_dir="$project/data/replay/raw/date=$replay_day"
mkdir -p "$raw_dir"

trap 'rm -f "$raw_dir/complaints.csv.download"' EXIT

aws s3 cp \
    "s3://cfpb-team6-data-339713003093/raw/daily/date=$replay_day/complaints.csv" \
    "$raw_dir/complaints.csv.download"

if [[ -f "$raw_dir/complaints.csv" ]]; then
    cmp -s "$raw_dir/complaints.csv" "$raw_dir/complaints.csv.download" || {
        echo "Source differs from local file; stopped for review"
        exit 1
    }
    rm "$raw_dir/complaints.csv.download"
else
    mv "$raw_dir/complaints.csv.download" "$raw_dir/complaints.csv"
fi

"$python_bin" "$project/scripts/prepare_replay_day.py" \
    --date "$replay_day"

"$python_bin" "$project/scripts/import_replay_day.py" \
    --date "$replay_day"


"$python_bin" "$HOME/cfpb-anomaly/anomaly_detection_replay.py" \
    --output-dir "$project/data/replay/anomaly_outputs"

"$python_bin" "$project/scripts/import_anomaly_replay.py"

echo "Replay pipeline completed: $replay_day"
