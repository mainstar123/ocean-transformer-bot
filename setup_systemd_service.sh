#!/bin/bash
# Setup systemd service for Ocean Predictoor Bot
# This script creates and configures a systemd service for 24/7 bot operation

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Systemd Service Setup${NC}"
echo -e "${GREEN}Ocean Predictoor Bot${NC}"
echo -e "${GREEN}================================${NC}\n"

# Check for uninstall/remove command
if [ "$1" = "remove" ] || [ "$1" = "uninstall" ] || [ "$1" = "--remove" ] || [ "$1" = "--uninstall" ]; then
    # Determine which service to remove
    REMOVE_MODE="${2:-sim}"
    if [ "$REMOVE_MODE" = "sim" ] || [ "$REMOVE_MODE" = "simulation" ]; then
        SERVICE_NAME="predictoor-bot-sim"
    elif [ "$REMOVE_MODE" = "multisim" ]; then
        SERVICE_NAME="predictoor-bot-multisim"
    else
        SERVICE_NAME="predictoor-bot"
    fi
    
    # Check if running as root
    if [ "$EUID" -ne 0 ]; then 
        echo -e "${RED}Error: This command must be run as root (use sudo)${NC}"
        echo -e "${YELLOW}Usage: sudo ./setup_systemd_service.sh remove [mainnet|testnet|sim|multisim]${NC}"
        exit 1
    fi
    
    echo -e "${YELLOW}Removing systemd service: $SERVICE_NAME${NC}"
    
    # Stop the service
    if systemctl is-active --quiet $SERVICE_NAME 2>/dev/null; then
        echo -e "${YELLOW}Stopping service...${NC}"
        systemctl stop $SERVICE_NAME
    fi
    
    # Disable the service
    if systemctl is-enabled --quiet $SERVICE_NAME 2>/dev/null; then
        echo -e "${YELLOW}Disabling service...${NC}"
        systemctl disable $SERVICE_NAME
    fi
    
    # Remove the service file
    SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
    if [ -f "$SERVICE_FILE" ]; then
        rm -f "$SERVICE_FILE"
        echo -e "${GREEN}✓ Removed service file: $SERVICE_FILE${NC}"
    else
        echo -e "${YELLOW}Service file not found: $SERVICE_FILE${NC}"
    fi
    
    # Reload systemd
    systemctl daemon-reload
    echo -e "${GREEN}✓ Systemd daemon reloaded${NC}"
    
    # Check if cleaned env file exists and optionally remove it
    SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
    CLEANED_CONFIG="$SCRIPT_DIR/pdr_config.systemd.env"
    if [ -f "$CLEANED_CONFIG" ]; then
        read -p "Remove cleaned env file ($CLEANED_CONFIG)? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            rm -f "$CLEANED_CONFIG"
            echo -e "${GREEN}✓ Removed cleaned env file${NC}"
        fi
    fi
    
    echo ""
    echo -e "${GREEN}================================${NC}"
    echo -e "${GREEN}Service Removed Successfully!${NC}"
    echo -e "${GREEN}================================${NC}\n"
    exit 0
fi

# Check if running as root (needed for systemd)
if [ "$EUID" -ne 0 ]; then 
    echo -e "${RED}Error: This script must be run as root (use sudo)${NC}"
    echo -e "${YELLOW}Usage: sudo ./setup_systemd_service.sh [mainnet|testnet|sim|multisim|remove]${NC}"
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

# Determine mode (default: mainnet)
MODE="${1:-mainnet}"
if [ "$MODE" = "mainnet" ]; then
    NETWORK_ARG="sapphire-mainnet"
    COMMAND="predictoor"
    MODE_DESC="Mainnet"
elif [ "$MODE" = "testnet" ]; then
    NETWORK_ARG="sapphire-testnet"
    COMMAND="predictoor"
    MODE_DESC="Testnet"
elif [ "$MODE" = "sim" ] || [ "$MODE" = "simulation" ]; then
    NETWORK_ARG=""
    COMMAND="sim"
    MODE_DESC="Simulation"
elif [ "$MODE" = "multisim" ]; then
    NETWORK_ARG=""
    COMMAND="multisim"
    MODE_DESC="Multisim"
else
    echo -e "${RED}Error: Invalid mode. Use 'mainnet', 'testnet', 'sim', or 'multisim'${NC}"
    echo -e "${YELLOW}Usage: sudo ./setup_systemd_service.sh [mainnet|testnet|sim|multisim]${NC}"
    exit 1
fi

# Create logs directory
LOGS_DIR="$PROJECT_DIR/logs"
mkdir -p "$LOGS_DIR"
chown -R $REAL_USER:$REAL_USER "$LOGS_DIR"

# Service name (include mode for clarity)
if [ "$MODE" = "sim" ] || [ "$MODE" = "simulation" ]; then
    SERVICE_NAME="predictoor-bot-sim"
    OUTPUT_LOG_FILE="output_sim.txt"
    LOG_STDOUT="$LOGS_DIR/output_sim.txt"
    LOG_STDERR="$LOGS_DIR/output_sim.txt"
elif [ "$MODE" = "multisim" ]; then
    SERVICE_NAME="predictoor-bot-multisim"
    OUTPUT_LOG_FILE="output_multi_sim.txt"
    LOG_STDOUT="$LOGS_DIR/output_multi_sim.txt"
    LOG_STDERR="$LOGS_DIR/output_multi_sim.txt"
else
SERVICE_NAME="predictoor-bot"
    OUTPUT_LOG_FILE="output_mainnet.txt"
    LOG_STDOUT="$LOGS_DIR/output_mainnet.txt"
    LOG_STDERR="$LOGS_DIR/output_mainnet.txt"
fi
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

echo -e "${BLUE}Configuration:${NC}"
echo -e "  Project Directory: $PROJECT_DIR"
echo -e "  User: $REAL_USER"
echo -e "  Mode: $MODE_DESC"
if [ -n "$NETWORK_ARG" ]; then
echo -e "  Network: $NETWORK_ARG"
fi
echo -e "  Command: $COMMAND"
echo -e "  Service Name: $SERVICE_NAME"
echo -e "  Logs Directory: $LOGS_DIR"
echo -e "  Stdout Log: $LOG_STDOUT"
echo -e "  Stderr Log: $LOG_STDERR"
echo ""

# Create systemd service file
echo -e "${YELLOW}Creating systemd service file...${NC}"

cat > "$SERVICE_FILE" << EOF
[Unit]
Description=Ocean Predictoor Bot ($MODE_DESC)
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
# Note: systemd EnvironmentFile doesn't support 'export' keyword
# We'll create a cleaned version if needed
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

# Set log file environment variable for Python code
Environment="OUTPUT_LOG_FILE=$OUTPUT_LOG_FILE"

# Run the bot
EOF

# Add the appropriate command based on mode
if [ "$COMMAND" = "sim" ]; then
    echo "ExecStart=$PDR_BIN sim $PROJECT_DIR/my_ppss.yaml" >> "$SERVICE_FILE"
elif [ "$COMMAND" = "multisim" ]; then
    echo "ExecStart=$PDR_BIN multisim $PROJECT_DIR/my_ppss.yaml" >> "$SERVICE_FILE"
else
    echo "ExecStart=$PDR_BIN predictoor $PROJECT_DIR/my_ppss.yaml $NETWORK_ARG" >> "$SERVICE_FILE"
fi

cat >> "$SERVICE_FILE" << EOF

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

echo -e "${GREEN}✓ Service file created: $SERVICE_FILE${NC}"

# Reload systemd
echo -e "${YELLOW}Reloading systemd daemon...${NC}"
systemctl daemon-reload
echo -e "${GREEN}✓ Systemd daemon reloaded${NC}"

# Enable service (start on boot)
echo -e "${YELLOW}Enabling service (auto-start on boot)...${NC}"
systemctl enable $SERVICE_NAME
echo -e "${GREEN}✓ Service enabled${NC}"

echo ""
echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Setup Complete!${NC}"
echo -e "${GREEN}================================${NC}\n"

echo -e "${BLUE}Useful commands:${NC}"
echo -e "  Start bot:     ${GREEN}sudo systemctl start $SERVICE_NAME${NC}"
echo -e "  Stop bot:      ${GREEN}sudo systemctl stop $SERVICE_NAME${NC}"
echo -e "  Restart bot:   ${GREEN}sudo systemctl restart $SERVICE_NAME${NC}"
echo -e "  Check status:  ${GREEN}sudo systemctl status $SERVICE_NAME${NC}"
echo -e "  View logs:     ${GREEN}sudo journalctl -u $SERVICE_NAME -f${NC}"
echo -e "  View log file: ${GREEN}tail -f $LOG_STDOUT${NC}"
echo -e "  Disable:       ${GREEN}sudo systemctl disable $SERVICE_NAME${NC}"
echo -e "  Remove:        ${GREEN}sudo ./setup_systemd_service.sh remove $MODE${NC}"
echo ""

read -p "Start the service now? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    systemctl start $SERVICE_NAME
    sleep 2
    systemctl status $SERVICE_NAME --no-pager
    echo ""
    echo -e "${GREEN}Bot is now running!${NC}"
    echo -e "${YELLOW}View logs with: sudo journalctl -u $SERVICE_NAME -f${NC}"
    echo -e "${YELLOW}Or view log file: tail -f $LOG_STDOUT${NC}"
fi

echo ""
echo -e "${GREEN}Done!${NC}"

