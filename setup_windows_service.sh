#!/bin/bash
# Setup Windows Service for Ocean Predictoor Bot (Git Bash compatible)
# This script uses NSSM (Non-Sucking Service Manager) to create a Windows service

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Windows Service Setup${NC}"
echo -e "${GREEN}Ocean Predictoor Bot${NC}"
echo -e "${GREEN}================================${NC}\n"

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Check if running as administrator
if ! net session >/dev/null 2>&1; then
    echo -e "${RED}Error: This script must be run as Administrator${NC}"
    echo -e "${YELLOW}Right-click Git Bash and select 'Run as administrator'${NC}"
    echo -e "${YELLOW}Or run: winpty cmd.exe //c 'setup_windows_service.bat ${1:-mainnet}'${NC}"
    exit 1
fi

# Determine network (default: mainnet)
NETWORK="${1:-mainnet}"
if [ "$NETWORK" = "mainnet" ]; then
    NETWORK_ARG="sapphire-mainnet"
elif [ "$NETWORK" = "testnet" ]; then
    NETWORK_ARG="sapphire-testnet"
else
    echo -e "${RED}Error: Invalid network. Use 'mainnet' or 'testnet'${NC}"
    exit 1
fi

# Service name
SERVICE_NAME="PredictoorBot"

# Check if NSSM is available
if command -v nssm &> /dev/null; then
    NSSM="nssm"
elif [ -f "$SCRIPT_DIR/nssm.exe" ]; then
    NSSM="$SCRIPT_DIR/nssm.exe"
else
    echo -e "${YELLOW}NSSM not found. Downloading...${NC}"
    echo ""
    read -p "Download NSSM automatically? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo -e "${YELLOW}Downloading NSSM...${NC}"
        curl -L -o nssm.zip "https://nssm.cc/release/nssm-2.24.zip"
        unzip -q nssm.zip -d nssm_temp
        # Find nssm.exe in the extracted folder
        NSSM_EXE=$(find nssm_temp -name "nssm.exe" | head -1)
        if [ -n "$NSSM_EXE" ]; then
            cp "$NSSM_EXE" "$SCRIPT_DIR/nssm.exe"
            NSSM="$SCRIPT_DIR/nssm.exe"
            rm -rf nssm_temp nssm.zip
            echo -e "${GREEN}✓ NSSM installed${NC}"
        else
            echo -e "${RED}Error: Failed to extract NSSM${NC}"
            exit 1
        fi
    else
        echo -e "${RED}Error: NSSM is required. Please install it manually.${NC}"
        echo -e "${YELLOW}Download from: https://nssm.cc/download${NC}"
        exit 1
    fi
fi

# Check if service already exists
if sc query "$SERVICE_NAME" &> /dev/null; then
    echo -e "${YELLOW}Service $SERVICE_NAME already exists.${NC}"
    read -p "Remove existing service? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo -e "${YELLOW}Stopping service...${NC}"
        net stop "$SERVICE_NAME" &> /dev/null
        echo -e "${YELLOW}Removing service...${NC}"
        "$NSSM" remove "$SERVICE_NAME" confirm
    else
        echo "Aborted."
        exit 1
    fi
fi

# Check if venv exists
if [ ! -f "venv/Scripts/python.exe" ]; then
    echo -e "${RED}Error: Virtual environment not found!${NC}"
    echo -e "${YELLOW}Please create it first: python -m venv venv${NC}"
    exit 1
fi

# Get full paths (convert to Windows format)
PYTHON_PATH=$(cygpath -w "$SCRIPT_DIR/venv/Scripts/python.exe")
WORK_DIR=$(cygpath -w "$SCRIPT_DIR")
LOGS_DIR="$SCRIPT_DIR/logs"

# Check if pdr script exists
if [ ! -f "pdr" ]; then
    echo -e "${RED}Error: pdr script not found!${NC}"
    echo -e "${YELLOW}The pdr script should be in the project root directory.${NC}"
    exit 1
fi

# Create logs directory
mkdir -p "$LOGS_DIR"

echo -e "${BLUE}Configuration:${NC}"
echo -e "  Service Name: $SERVICE_NAME"
echo -e "  Network: $NETWORK_ARG"
echo -e "  Working Directory: $WORK_DIR"
echo -e "  Python: $PYTHON_PATH"
echo ""

# Install service using NSSM
echo -e "${YELLOW}Installing service...${NC}"
"$NSSM" install "$SERVICE_NAME" "$PYTHON_PATH"
if [ $? -ne 0 ]; then
    echo -e "${RED}Error: Failed to install service${NC}"
    exit 1
fi

# Configure service
echo -e "${YELLOW}Configuring service...${NC}"
PDR_SCRIPT=$(cygpath -w "$SCRIPT_DIR/pdr")
"$NSSM" set "$SERVICE_NAME" AppParameters "\"$PDR_SCRIPT\" predictoor \"$WORK_DIR\\my_ppss.yaml\" $NETWORK_ARG"
"$NSSM" set "$SERVICE_NAME" AppDirectory "$WORK_DIR"
"$NSSM" set "$SERVICE_NAME" DisplayName "Ocean Predictoor Bot ($NETWORK_ARG)"
"$NSSM" set "$SERVICE_NAME" Description "Ocean Predictoor Bot - Makes predictions on blockchain"
"$NSSM" set "$SERVICE_NAME" Start SERVICE_AUTO_START
"$NSSM" set "$SERVICE_NAME" AppStdout "$(cygpath -w "$LOGS_DIR/bot_stdout.log")"
"$NSSM" set "$SERVICE_NAME" AppStderr "$(cygpath -w "$LOGS_DIR/bot_stderr.log")"
"$NSSM" set "$SERVICE_NAME" AppRotateFiles 1
"$NSSM" set "$SERVICE_NAME" AppRotateOnline 1
"$NSSM" set "$SERVICE_NAME" AppRotateSeconds 86400
"$NSSM" set "$SERVICE_NAME" AppRotateBytes 10485760

# Set environment variables if pdr_config.env exists
if [ -f "pdr_config.env" ]; then
    echo -e "${YELLOW}Loading environment from pdr_config.env...${NC}"
    while IFS='=' read -r key value; do
        # Skip comments and empty lines
        [[ "$key" =~ ^#.*$ ]] && continue
        [[ -z "$key" ]] && continue
        # Remove export keyword if present
        key=$(echo "$key" | sed 's/^export //')
        # Set environment variable
        "$NSSM" set "$SERVICE_NAME" AppEnvironmentExtra "$key=$value"
    done < pdr_config.env
fi

echo ""
echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Setup Complete!${NC}"
echo -e "${GREEN}================================${NC}\n"

echo -e "${BLUE}Useful commands:${NC}"
echo -e "  Start service:   ${GREEN}net start $SERVICE_NAME${NC}"
echo -e "  Stop service:    ${GREEN}net stop $SERVICE_NAME${NC}"
echo -e "  View status:     ${GREEN}sc query $SERVICE_NAME${NC}"
echo -e "  View logs:       ${GREEN}./manage_windows_service.sh logs${NC}"
echo -e "  Remove service:  ${GREEN}$NSSM remove $SERVICE_NAME confirm${NC}"
echo ""

read -p "Start the service now? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo -e "${YELLOW}Starting service...${NC}"
    net start "$SERVICE_NAME"
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✓ Service started successfully!${NC}"
        sc query "$SERVICE_NAME"
    else
        echo -e "${RED}Failed to start service. Check logs for errors.${NC}"
    fi
fi

echo ""
echo -e "${GREEN}Done!${NC}"

