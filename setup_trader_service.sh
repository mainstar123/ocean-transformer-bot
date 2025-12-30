#!/bin/bash

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Check if running as root (needed for systemd)
if [ "$EUID" -ne 0 ]; then 
    echo -e "${RED}Error: This script must be run as root (use sudo)${NC}"
    echo -e "${YELLOW}Usage: sudo ./setup_trader_service.sh${NC}"
    exit 1
fi

# Get the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Get current user (the one who ran sudo)
REAL_USER=${SUDO_USER:-$USER}
REAL_HOME=$(eval echo ~$REAL_USER)

# Get project directory
PROJECT_DIR="$SCRIPT_DIR"
VENV_DIR="$PROJECT_DIR/venv"
PYTHON_BIN="$VENV_DIR/bin/python"

# Check if virtual environment exists
if [ ! -f "$PYTHON_BIN" ]; then
    echo -e "${RED}Error: Virtual environment not found at $VENV_DIR${NC}"
    echo -e "${YELLOW}Please create it first: python3 -m venv venv${NC}"
    exit 1
fi

# Find pdr binary - check project root first, then venv/bin
if [ -f "$PROJECT_DIR/pdr" ]; then
    PDR_BIN="$PROJECT_DIR/pdr"
elif [ -f "$VENV_DIR/bin/pdr" ]; then
    PDR_BIN="$VENV_DIR/bin/pdr"
else
    echo -e "${RED}Error: pdr binary not found${NC}"
    echo -e "${YELLOW}Expected locations: $PROJECT_DIR/pdr or $VENV_DIR/bin/pdr${NC}"
    exit 1
fi

# Check if pdr_config.env exists
CONFIG_FILE="$PROJECT_DIR/pdr_config.env"
if [ ! -f "$CONFIG_FILE" ]; then
    echo -e "${YELLOW}Warning: pdr_config.env not found${NC}"
    echo -e "${YELLOW}The service will use environment variables from system${NC}"
    read -p "Continue anyway? (y/n) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# Service configuration
SERVICE_NAME="trader-bot"
NETWORK_ARG="sapphire-mainnet"
COMMAND="trader"
MODE_DESC="Trading Bot (Mainnet)"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
LOGS_DIR="$PROJECT_DIR/logs"
LOG_STDOUT="$LOGS_DIR/trader_stdout.log"
LOG_STDERR="$LOGS_DIR/trader_stderr.log"

# Create logs directory
mkdir -p "$LOGS_DIR"
chown -R $REAL_USER:$REAL_USER "$LOGS_DIR"

echo -e "${BLUE}Configuration:${NC}"
echo -e "  Project Directory: $PROJECT_DIR"
echo -e "  User: $REAL_USER"
echo -e "  Mode: $MODE_DESC"
echo -e "  Network: $NETWORK_ARG"
echo -e "  Command: $COMMAND 2"
echo -e "  Service Name: $SERVICE_NAME"
echo -e "  Logs Directory: $LOGS_DIR"
echo -e "  Stdout Log: $LOG_STDOUT"
echo -e "  Stderr Log: $LOG_STDERR"
echo ""

# Create systemd service file
echo -e "${YELLOW}Creating systemd service file...${NC}"

cat > "$SERVICE_FILE" << EOF
[Unit]
Description=Ocean Trading Bot ($MODE_DESC)
After=network.target

[Service]
Type=simple
User=$REAL_USER
Group=$REAL_USER
WorkingDirectory=$PROJECT_DIR
Environment="PATH=$PROJECT_DIR:$VENV_DIR/bin:/usr/local/bin:/usr/bin:/bin"
Environment="HOME=$REAL_HOME"

# Load environment variables from pdr_config.env if it exists
EOF

# Add environment file if it exists
if [ -f "$CONFIG_FILE" ]; then
    # Check if file contains 'export' keywords
    if grep -q "^export " "$CONFIG_FILE"; then
        # Create a cleaned version in project directory
        CLEANED_CONFIG="$PROJECT_DIR/pdr_config.systemd.env"
        # Remove 'export ' from beginning of lines, keep comments and empty lines
        sed 's/^export //' "$CONFIG_FILE" > "$CLEANED_CONFIG"
        chown $REAL_USER:$REAL_USER "$CLEANED_CONFIG"
        echo "EnvironmentFile=$CLEANED_CONFIG" >> "$SERVICE_FILE"
        echo -e "${YELLOW}Note: Created cleaned env file (removed 'export' keywords) for systemd: $CLEANED_CONFIG${NC}"
    else
        echo "EnvironmentFile=$CONFIG_FILE" >> "$SERVICE_FILE"
    fi
fi

cat >> "$SERVICE_FILE" << EOF

# Run the trading bot (approach 2: two-sided model-based)
ExecStart=$PDR_BIN trader 2 $PROJECT_DIR/my_ppss.yaml $NETWORK_ARG

# Restart policy
Restart=always
RestartSec=10

# Logging (service-specific log files)
StandardOutput=append:$LOG_STDOUT
StandardError=append:$LOG_STDERR

# Security (optional - uncomment if needed)
# NoNewPrivileges=true
# PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

# Reload systemd
systemctl daemon-reload
echo -e "${GREEN}✓ Systemd daemon reloaded${NC}"

# Enable service
systemctl enable "$SERVICE_NAME"
echo -e "${GREEN}✓ Service enabled${NC}"

echo ""
echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Trader Service Setup Complete!${NC}"
echo -e "${GREEN}================================${NC}\n"

echo -e "${BLUE}Useful commands:${NC}"
echo -e "  Start service:   ${GREEN}sudo systemctl start $SERVICE_NAME${NC}"
echo -e "  Stop service:    ${GREEN}sudo systemctl stop $SERVICE_NAME${NC}"
echo -e "  Restart service: ${GREEN}sudo systemctl restart $SERVICE_NAME${NC}"
echo -e "  View status:     ${GREEN}sudo systemctl status $SERVICE_NAME${NC}"
echo -e "  View logs:       ${GREEN}tail -f $LOG_STDOUT${NC}"
echo -e "  View errors:     ${GREEN}tail -f $LOG_STDERR${NC}"
echo ""

read -p "Start the service now? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo -e "${YELLOW}Starting service...${NC}"
    systemctl start "$SERVICE_NAME"
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ Service started successfully!${NC}"
        systemctl status "$SERVICE_NAME" --no-pager -l
    else
        echo -e "${RED}Failed to start service. Check logs for errors.${NC}"
        echo -e "${YELLOW}Run: sudo journalctl -xeu $SERVICE_NAME${NC}"
    fi
fi

echo ""
echo -e "${GREEN}Done!${NC}"

