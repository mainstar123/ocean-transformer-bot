#!/bin/bash
# Simple script to manage the Predictoor Bot Windows service (Git Bash compatible)
# Usage: ./manage_windows_service.sh [start|stop|restart|status|logs|logfile|remove]

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

SERVICE_NAME="PredictoorBot"
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

# Find NSSM
if command -v nssm &> /dev/null; then
    NSSM="nssm"
elif [ -f "$SCRIPT_DIR/nssm.exe" ]; then
    NSSM="$SCRIPT_DIR/nssm.exe"
else
    NSSM="nssm"
fi

show_usage() {
    echo -e "${BLUE}Usage:${NC} $0 [command]"
    echo ""
    echo -e "${BLUE}Commands:${NC}"
    echo -e "  ${GREEN}start${NC}     - Start the bot service"
    echo -e "  ${GREEN}stop${NC}      - Stop the bot service"
    echo -e "  ${GREEN}restart${NC}   - Restart the bot service"
    echo -e "  ${GREEN}status${NC}    - Show service status"
    echo -e "  ${GREEN}logs${NC}      - View live logs (last 50 lines)"
    echo -e "  ${GREEN}logfile${NC}   - View log file (tail -f equivalent)"
    echo -e "  ${GREEN}remove${NC}    - Remove the service (requires admin)"
    echo -e "  ${GREEN}setup${NC}     - Run setup script (requires admin)"
    echo ""
    echo -e "${BLUE}Examples:${NC}"
    echo -e "  $0 start"
    echo -e "  $0 logs"
    echo -e "  $0 status"
}

case "${1:-}" in
    start)
        echo -e "${YELLOW}Starting $SERVICE_NAME...${NC}"
        net start "$SERVICE_NAME"
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✓ Service started successfully!${NC}"
        else
            echo -e "${RED}Failed to start service. Make sure you run as Administrator.${NC}"
        fi
        ;;
    stop)
        echo -e "${YELLOW}Stopping $SERVICE_NAME...${NC}"
        net stop "$SERVICE_NAME"
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✓ Service stopped successfully!${NC}"
        else
            echo -e "${YELLOW}Service may not be running.${NC}"
        fi
        ;;
    restart)
        echo -e "${YELLOW}Restarting $SERVICE_NAME...${NC}"
        net stop "$SERVICE_NAME" &> /dev/null
        sleep 2
        net start "$SERVICE_NAME"
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✓ Service restarted successfully!${NC}"
        else
            echo -e "${RED}Failed to restart service.${NC}"
        fi
        ;;
    status)
        sc query "$SERVICE_NAME"
        ;;
    logs)
        if [ -f "logs/bot_stdout.log" ]; then
            echo -e "${BLUE}Last 50 lines of bot_stdout.log:${NC}"
            echo -e "${BLUE}===============================${NC}"
            tail -n 50 "logs/bot_stdout.log"
        else
            echo -e "${RED}Log file not found: logs/bot_stdout.log${NC}"
            exit 1
        fi
        ;;
    logfile)
        if [ -f "logs/bot_stdout.log" ]; then
            echo -e "${BLUE}Viewing log file (Ctrl+C to exit):${NC}"
            echo -e "${BLUE}===============================${NC}"
            tail -f "logs/bot_stdout.log"
        else
            echo -e "${RED}Log file not found: logs/bot_stdout.log${NC}"
            exit 1
        fi
        ;;
    remove)
        if ! net session >/dev/null 2>&1; then
            echo -e "${RED}Error: This command requires Administrator privileges${NC}"
            echo -e "${YELLOW}Right-click Git Bash and select 'Run as administrator'${NC}"
            exit 1
        fi
        echo -e "${YELLOW}Removing service $SERVICE_NAME...${NC}"
        net stop "$SERVICE_NAME" &> /dev/null
        "$NSSM" remove "$SERVICE_NAME" confirm
        if [ $? -eq 0 ]; then
            echo -e "${GREEN}✓ Service removed successfully!${NC}"
        else
            echo -e "${RED}Failed to remove service.${NC}"
        fi
        ;;
    setup)
        if ! net session >/dev/null 2>&1; then
            echo -e "${RED}Error: This command requires Administrator privileges${NC}"
            echo -e "${YELLOW}Right-click Git Bash and select 'Run as administrator'${NC}"
            exit 1
        fi
        ./setup_windows_service.sh "${2:-mainnet}"
        ;;
    *)
        show_usage
        exit 1
        ;;
esac

