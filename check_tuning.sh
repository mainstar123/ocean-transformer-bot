#!/bin/bash
# Quick check of tuning service status

cd /home/ocean/ocean_predictoor_bot

echo "🔍 TUNING STATUS CHECK"
echo "======================"

# Check if process is running
if [ -f tuning.pid ] && kill -0 $(cat tuning.pid) 2>/dev/null; then
    echo "✅ Status: RUNNING"
    echo "   PID: $(cat tuning.pid)"

    # Show runtime
    if [ -f tuning.log ]; then
        START_TIME=$(head -1 tuning.log | cut -d' ' -f1-2 | sed 's/,.*//')
        if [ ! -z "$START_TIME" ]; then
            echo "   Started: $START_TIME"
        fi
    fi

    # Show progress
    if [ -f tuning_results.csv ]; then
        COMPLETED=$(wc -l < tuning_results.csv)
        COMPLETED=$((COMPLETED - 1))  # Subtract header
        echo "   Progress: $COMPLETED/25 experiments completed"

        # Show best score
        if [ $COMPLETED -gt 0 ]; then
            BEST_SCORE=$(tail -n +2 tuning_results.csv | cut -d',' -f13 | sort -n | tail -1)
            echo "   Best accuracy: ${BEST_SCORE}"
        fi
    fi

    # Show ETA
    if [ -f tuning_results.csv ]; then
        COMPLETED=$(wc -l < tuning_results.csv)
        COMPLETED=$((COMPLETED - 1))
        if [ $COMPLETED -gt 1 ]; then
            REMAINING=$((25 - COMPLETED))
            echo "   Remaining: $REMAINING experiments"
        fi
    fi

else
    echo "❌ Status: NOT RUNNING"

    if [ -f tuning_results.csv ]; then
        COMPLETED=$(wc -l < tuning_results.csv)
        COMPLETED=$((COMPLETED - 1))
        echo "   Last run completed: $COMPLETED experiments"

        if [ $COMPLETED -gt 0 ]; then
            BEST_SCORE=$(tail -n +2 tuning_results.csv | cut -d',' -f13 | sort -n | tail -1)
            echo "   Best accuracy achieved: ${BEST_SCORE}"
        fi
    fi
fi

echo ""
echo "📋 COMMANDS:"
echo "   ./start_tuning_service.sh    # Start/restart tuning"
echo "   python3 tuning_monitor.py status    # Detailed status"
echo "   python3 tuning_monitor.py stop      # Stop tuning"
