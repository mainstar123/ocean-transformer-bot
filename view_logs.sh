#!/bin/bash
# View logs for predictoor bot services
# Usage: ./view_logs.sh [sim|multisim|bot|both]

LOGS_DIR="/home/ocean/ocean_predictoor_bot/logs"

case "${1:-both}" in
    sim)
        echo "=== SIM SERVICE LOGS ==="
        if [ -f "$LOGS_DIR/output_sim.txt" ]; then
            tail -f "$LOGS_DIR/output_sim.txt"
        else
            echo "Sim log file not found: $LOGS_DIR/output_sim.txt"
            echo "Is the service running? Check with: sudo systemctl status predictoor-bot-sim"
        fi
        ;;
    multisim)
        echo "=== MULTISIM SERVICE LOGS ==="
        if [ -f "$LOGS_DIR/output_multi_sim.txt" ]; then
            tail -f "$LOGS_DIR/output_multi_sim.txt"
        else
            echo "Multisim log file not found: $LOGS_DIR/output_multi_sim.txt"
            echo "Is the service running? Check with: sudo systemctl status predictoor-bot-multisim"
        fi
        ;;
    bot)
        echo "=== MAIN BOT SERVICE LOGS (predictoor-bot.service) ==="
        if [ -f "$LOGS_DIR/output_mainnet.txt" ]; then
            tail -f "$LOGS_DIR/output_mainnet.txt"
        else
            echo "Bot log file not found: $LOGS_DIR/output_mainnet.txt"
            echo "Is the service running? Check with: sudo systemctl status predictoor-bot"
        fi
        ;;
    both|*)
        echo "=== VIEWING ALL SERVICES (Press Ctrl+C to exit) ==="
        echo ""
        # Use multitail if available, otherwise use tail with multiple files
        if command -v multitail &> /dev/null; then
            multitail -s 3 \
                -l "tail -f $LOGS_DIR/output_sim.txt" \
                -l "tail -f $LOGS_DIR/output_multi_sim.txt" \
                -l "tail -f $LOGS_DIR/output_mainnet.txt"
        else
            # Fallback: use tail for all files
            echo "Note: Install 'multitail' for better multi-file viewing: sudo apt install multitail"
            echo ""
            echo "=== SIM LOG ==="
            if [ -f "$LOGS_DIR/output_sim.txt" ]; then
                tail -f "$LOGS_DIR/output_sim.txt" &
                SIM_PID=$!
            else
                echo "Sim log not found"
                SIM_PID=""
            fi
            echo "=== MULTISIM LOG ==="
            if [ -f "$LOGS_DIR/output_multi_sim.txt" ]; then
                tail -f "$LOGS_DIR/output_multi_sim.txt" &
                MULTISIM_PID=$!
            else
                echo "Multisim log not found"
                MULTISIM_PID=""
            fi
            echo "=== BOT LOG ==="
            if [ -f "$LOGS_DIR/output_mainnet.txt" ]; then
                tail -f "$LOGS_DIR/output_mainnet.txt" &
                BOT_PID=$!
            else
                echo "Bot log not found"
                BOT_PID=""
            fi
            # Wait only for PIDs that were actually started
            if [ -n "$SIM_PID" ] || [ -n "$MULTISIM_PID" ] || [ -n "$BOT_PID" ]; then
                wait $SIM_PID $MULTISIM_PID $BOT_PID 2>/dev/null
            else
                echo "No log files found. Are the services running?"
            fi
        fi
        ;;
esac

