#!/bin/bash
echo "🔍 Monitoring data fetch progress to 10,500 points per feed..."
echo "Press Ctrl+C to stop monitoring"
echo ""

while true; do
    echo "$(date +%H:%M:%S) - Checking progress..."
    source venv/bin/activate && python3 -c "
import pandas as pd, os
files = [f for f in os.listdir(lake_data) if f.endswith(.parquet)]
required = 10500
ready = 0
total = len(files)
for f in sorted(files):
    try:
        df = pd.read_parquet(flake_data/{f})
        current = len(df)
        if current >= required:
            ready += 1
    except: pass
print(f✅ Ready feeds: {ready}/{total})
if ready == total:
    print(🎉 ALL FEEDS READY! No more "Too little data" errors.)
    exit(0)
" 2>/dev/null
    echo ""
    sleep 30
done
