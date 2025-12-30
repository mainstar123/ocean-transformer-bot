#!/bin/bash
# Start hyperparameter tuning service in background

echo "🎯 STARTING RTX 4090 HYPERPARAMETER TUNING SERVICE"
echo "=================================================="
echo "Expected duration: 4-6 hours"
echo "Expected improvement: 51.2% → 65%+ accuracy"
echo ""

cd /home/ocean/ocean_predictoor_bot

# Kill any existing tuning process
if [ -f tuning.pid ]; then
    echo "Stopping existing tuning process..."
    kill $(cat tuning.pid) 2>/dev/null || true
    rm -f tuning.pid
fi

# Start new tuning process
echo "Starting Bayesian optimization (25 experiments)..."
nohup python3 hyperparameter_tuning.py > tuning_output.log 2>&1 &
echo $! > tuning.pid

echo "✅ Tuning service started!"
echo "   PID: $(cat tuning.pid)"
echo ""
echo "📊 MONITOR COMMANDS:"
echo "   ./check_tuning.sh           # Quick status"
echo "   python3 tuning_monitor.py status    # Detailed status"
echo "   python3 tuning_monitor.py stop      # Stop tuning"
echo ""
echo "📁 LOG FILES:"
echo "   tuning.log                  # Progress log"
echo "   tuning_output.log           # Process output"
echo "   tuning_results.csv          # Experiment results"
echo ""
echo "The tuning will run automatically and save the best configuration to best_config.yaml"
