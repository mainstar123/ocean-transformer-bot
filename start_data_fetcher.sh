#!/bin/bash
# Start Data Fetching Service for Ocean Predictoor Bot

echo "🚀 Starting Data Fetching Service..."
echo "This will continuously fetch training data until sufficient data is accumulated."
echo ""

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Get the directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Check if virtual environment exists
if [ ! -f "venv/bin/python" ]; then
    echo -e "${RED}Error: Virtual environment not found${NC}"
    exit 1
fi

# Check if already running
PIDFILE="logs/data_fetcher.pid"
if [ -f "$PIDFILE" ]; then
    if ps -p $(cat "$PIDFILE") > /dev/null 2>&1; then
        echo -e "${YELLOW}Data fetcher is already running (PID: $(cat $PIDFILE))${NC}"
        echo -e "${YELLOW}Stop it first with: kill $(cat $PIDFILE)${NC}"
        exit 1
    else
        echo -e "${YELLOW}Removing stale PID file${NC}"
        rm -f "$PIDFILE"
    fi
fi

# Create logs directory
mkdir -p logs

# Start the service
echo -e "${BLUE}Starting comprehensive data fetching service...${NC}"
echo "• Target: 16,000+ points per feed for all 20 feeds"
echo "• Method: Direct API fetching from Binance"
echo "• Logs: logs/data_fetching_service.log"
echo ""

# Load environment and start
if [ -f "pdr_config.env" ]; then
    bash -c "cd '$SCRIPT_DIR' && source venv/bin/activate && set -a && source pdr_config.env && set +a && nohup python fetch_all_data.py >> logs/data_fetching_service.log 2>&1 & echo \$! > '$PIDFILE'"
else
    bash -c "cd '$SCRIPT_DIR' && source venv/bin/activate && nohup python fetch_all_data.py >> logs/data_fetching_service.log 2>&1 & echo \$! > '$PIDFILE'"
fi

# Check if started successfully
sleep 2
if [ -f "$PIDFILE" ] && ps -p $(cat "$PIDFILE") > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Data fetching service started successfully!${NC}"
    echo -e "${GREEN}PID: $(cat $PIDFILE)${NC}"
    echo ""
    echo -e "${BLUE}Management commands:${NC}"
    echo -e "  Status: ${GREEN}ps -p \$(cat $PIDFILE)${NC}"
    echo -e "  Logs:   ${GREEN}tail -f logs/data_fetching_service.log${NC}"
    echo -e "  Stop:   ${GREEN}kill \$(cat $PIDFILE)${NC}"
    echo ""
    echo -e "${YELLOW}The service will run continuously until sufficient data is accumulated.${NC}"
    echo -e "${YELLOW}Check logs to monitor progress.${NC}"
else
    echo -e "${RED}❌ Failed to start data fetching service${NC}"
    rm -f "$PIDFILE"
    exit 1
fi
