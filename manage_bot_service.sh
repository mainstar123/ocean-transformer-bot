#!/bin/bash
# Simple script to manage the Predictoor Bot systemd service
# Usage: ./manage_bot_service.sh [start|stop|restart|status|logs|enable|disable]

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

SERVICE_NAME="predictoor-bot"
LOGS_DIR="logs"

# Check if running as root for certain commands
check_root() {
    if [ "$EUID" -ne 0 ]; then 
        echo -e "${RED}Error: This command requires root (use sudo)${NC}"
        exit 1
    fi
}

# Show usage
show_usage() {
    echo -e "${BLUE}Usage:${NC}"
    echo -e "  $0 [command]"
    echo ""
    echo -e "${BLUE}Commands:${NC}"
    echo -e "  ${GREEN}start${NC}     - Start the bot service"
    echo -e "  ${GREEN}stop${NC}      - Stop the bot service"
    echo -e "  ${GREEN}restart${NC}   - Restart the bot service"
    echo -e "  ${GREEN}status${NC}    - Show service status"
    echo -e "  ${GREEN}logs${NC}      - View live logs (Ctrl+C to exit)"
    echo -e "  ${GREEN}logfile${NC}   - View log file (tail -f)"
    echo -e "  ${GREEN}enable${NC}    - Enable auto-start on boot"
    echo -e "  ${GREEN}disable${NC}   - Disable auto-start on boot"
    echo -e "  ${GREEN}setup${NC}     - Run setup script (requires sudo)"
    echo ""
    echo -e "${BLUE}Examples:${NC}"
    echo -e "  $0 start"
    echo -e "  $0 logs"
    echo -e "  sudo $0 setup"
}

# Main command handler
case "${1:-}" in
    start)
        check_root
        echo -e "${YELLOW}Starting $SERVICE_NAME...${NC}"
        systemctl start $SERVICE_NAME
        sleep 1
        systemctl status $SERVICE_NAME --no-pager
        ;;
    stop)
        check_root
        echo -e "${YELLOW}Stopping $SERVICE_NAME...${NC}"
        systemctl stop $SERVICE_NAME
        echo -e "${GREEN}✓ Stopped${NC}"
        ;;
    restart)
        check_root
        echo -e "${YELLOW}Restarting $SERVICE_NAME...${NC}"
        systemctl restart $SERVICE_NAME
        sleep 1
        systemctl status $SERVICE_NAME --no-pager
        ;;
    status)
        if [ "$EUID" -eq 0 ]; then
            systemctl status $SERVICE_NAME --no-pager
        else
            sudo systemctl status $SERVICE_NAME --no-pager
        fi
        ;;
    logs)
        if [ "$EUID" -eq 0 ]; then
            journalctl -u $SERVICE_NAME -f
        else
            sudo journalctl -u $SERVICE_NAME -f
        fi
        ;;
    logfile)
        if [ -f "$LOGS_DIR/bot_stdout.log" ]; then
            tail -f "$LOGS_DIR/bot_stdout.log"
        else
            echo -e "${RED}Log file not found: $LOGS_DIR/bot_stdout.log${NC}"
            exit 1
        fi
        ;;
    enable)
        check_root
        echo -e "${YELLOW}Enabling $SERVICE_NAME (auto-start on boot)...${NC}"
        systemctl enable $SERVICE_NAME
        echo -e "${GREEN}✓ Enabled${NC}"
        ;;
    disable)
        check_root
        echo -e "${YELLOW}Disabling $SERVICE_NAME...${NC}"
        systemctl disable $SERVICE_NAME
        echo -e "${GREEN}✓ Disabled${NC}"
        ;;
    setup)
        check_root
        if [ -f "setup_systemd_service.sh" ]; then
            ./setup_systemd_service.sh "${2:-mainnet}"
        else
            echo -e "${RED}Error: setup_systemd_service.sh not found${NC}"
            exit 1
        fi
        ;;
    *)
        show_usage
        exit 1
        ;;
esac

