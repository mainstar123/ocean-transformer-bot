#!/bin/bash
# Data Accumulation Script for Ocean Predictoor Bot
# This script repeatedly starts the bot briefly to accumulate training data

echo "🚀 Starting Data Accumulation Process"
echo "This will repeatedly start/stop the bot to accumulate training data"
echo ""

# Configuration
BOT_RUNTIME=25          # Run bot for 25 seconds
CHECK_INTERVAL=30       # Wait 30 seconds between runs
REQUIRED_POINTS=12500   # Minimum points per feed needed
LOG_FILE="logs/data_accumulation.log"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

# Function to check data status
check_data_status() {
    echo "$(date): Checking data status..." >> "$LOG_FILE"

    # Count total parquet files and estimate data size
    FILE_COUNT=$(ls lake_data/*.parquet 2>/dev/null | wc -l)
    TOTAL_SIZE=$(du -sh lake_data/ 2>/dev/null | cut -f1)

    echo "Data files: $FILE_COUNT, Total size: $TOTAL_SIZE" >> "$LOG_FILE"

    # Try to get a sample file size to estimate total data points
    SAMPLE_FILE=$(ls lake_data/*.parquet 2>/dev/null | head -1)
    if [ -f "$SAMPLE_FILE" ]; then
        # This is approximate - assumes similar file sizes
        ESTIMATED_POINTS=$((FILE_COUNT * 11432))  # Based on previous file sizes
        echo "Estimated total data points: $ESTIMATED_POINTS" >> "$LOG_FILE"

        if [ $ESTIMATED_POINTS -gt 250000 ]; then  # 12,500 points * 20 feeds = 250,000
            echo "$(date): ✅ SUFFICIENT DATA ACCUMULATED!" >> "$LOG_FILE"
            echo -e "${GREEN}✅ SUFFICIENT DATA ACCUMULATED!${NC}"
            echo "Ready to start training."
            exit 0
        fi
    fi
}

# Function to run bot cycle
run_bot_cycle() {
    echo "$(date): Starting bot for $BOT_RUNTIME seconds..." >> "$LOG_FILE"

    # Start bot in background
    ./pdr predictoor my_ppss.yaml sapphire-mainnet >> logs/output_mainnet.txt 2>&1 &
    BOT_PID=$!

    # Let it run
    sleep $BOT_RUNTIME

    # Stop bot
    kill $BOT_PID 2>/dev/null
    wait $BOT_PID 2>/dev/null

    echo "$(date): Bot stopped after $BOT_RUNTIME seconds" >> "$LOG_FILE"
}

# Main loop
CYCLE=1
echo "Starting data accumulation cycles..." | tee -a "$LOG_FILE"
echo "Press Ctrl+C to stop manually" | tee -a "$LOG_FILE"
echo "" | tee -a "$LOG_FILE"

while true; do
    echo -e "${BLUE}=== Cycle $CYCLE ===${NC}"

    # Check current data status
    check_data_status

    # Run bot to fetch more data
    echo -e "${YELLOW}Running bot for $BOT_RUNTIME seconds to fetch data...${NC}"
    run_bot_cycle

    echo -e "${GREEN}Cycle $CYCLE completed${NC}"
    echo -e "${YELLOW}Waiting $CHECK_INTERVAL seconds before next cycle...${NC}"
    echo ""

    sleep $CHECK_INTERVAL
    CYCLE=$((CYCLE + 1))
done
