#!/bin/bash
# Ocean Predictoor Bot Launcher
# This script automatically loads environment variables and runs the bot

# Get the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Ocean Predictoor Bot Launcher${NC}"
echo -e "${GREEN}================================${NC}\n"

# Activate virtual environment
if [ -f "venv/Scripts/activate" ]; then
    echo -e "${YELLOW}Activating virtual environment...${NC}"
    source venv/Scripts/activate
elif [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo -e "${RED}Error: Virtual environment not found!${NC}"
    exit 1
fi

# Set PATH if not already set
export PATH="$PATH:."

# Load environment variables from pdr_config.env if it exists
if [ -f "pdr_config.env" ]; then
    echo -e "${YELLOW}Loading environment variables from pdr_config.env...${NC}"
    set -a
    source pdr_config.env
    set +a
    echo -e "${GREEN}✓ Environment loaded from pdr_config.env${NC}"
else
    echo -e "${YELLOW}Note: pdr_config.env not found. Using environment variables from shell.${NC}"
    echo -e "${YELLOW}  (Create pdr_config.env with your PRIVATE_KEY if needed)${NC}"
fi

# Check if PRIVATE_KEY is set (required for blockchain operations)
if [ -z "$PRIVATE_KEY" ]; then
    if [ "$1" = "sim" ]; then
        # Simulation mode doesn't need PRIVATE_KEY
        echo -e "${GREEN}✓ Simulation mode - PRIVATE_KEY not required${NC}"
    else
        echo -e "${RED}Error: PRIVATE_KEY not set!${NC}"
        echo -e "${YELLOW}  Set it via:${NC}"
        echo -e "${YELLOW}    export PRIVATE_KEY=0xYOUR_PRIVATE_KEY${NC}"
        echo -e "${YELLOW}  Or create pdr_config.env with:${NC}"
        echo -e "${YELLOW}    export PRIVATE_KEY=0xYOUR_PRIVATE_KEY${NC}"
        exit 1
    fi
else
    echo -e "${GREEN}✓ PRIVATE_KEY is set${NC}"
fi

# Display wallet address if available
if [ -n "$WALLET_ADDRESS" ]; then
    echo -e "${GREEN}✓ Wallet: $WALLET_ADDRESS${NC}"
fi

# Ensure logs directory exists
LOGS_DIR="$SCRIPT_DIR/logs"
if [ ! -d "$LOGS_DIR" ]; then
    mkdir -p "$LOGS_DIR"
    echo -e "${GREEN}✓ Created logs directory: $LOGS_DIR${NC}"
fi

# Determine log file based on mode
if [ "$1" = "sim" ]; then
    LOG_FILE="$LOGS_DIR/output_sim.txt"
elif [ "$1" = "testnet" ]; then
    LOG_FILE="$LOGS_DIR/output_testnet.txt"
elif [ "$1" = "mainnet" ] || [ -z "$1" ]; then
    LOG_FILE="$LOGS_DIR/output_mainnet.txt"
else
    # For custom commands, don't set a log file
    LOG_FILE=""
fi

# Create log file if it doesn't exist and we have a log file path
if [ -n "$LOG_FILE" ] && [ ! -f "$LOG_FILE" ]; then
    touch "$LOG_FILE"
    echo -e "${GREEN}✓ Created log file: $LOG_FILE${NC}"
fi

# Run the bot with provided arguments or defaults
# If LOG_FILE is set, append output to log file while also showing on screen
if [ "$1" = "sim" ]; then
    echo -e "${GREEN}✓ Mode: SIMULATION (offline, no blockchain)${NC}\n"
    echo -e "${YELLOW}Running in simulation mode...${NC}"
    if [ -n "$LOG_FILE" ]; then
        pdr sim my_ppss.yaml 2>&1 | tee -a "$LOG_FILE"
    else
    pdr sim my_ppss.yaml
    fi
elif [ "$1" = "testnet" ]; then
    echo -e "${GREEN}✓ Network: TESTNET (sapphire-testnet)${NC}\n"
    echo -e "${YELLOW}Running on testnet...${NC}"
    if [ -n "$LOG_FILE" ]; then
        pdr predictoor my_ppss.yaml sapphire-testnet 2>&1 | tee -a "$LOG_FILE"
    else
    pdr predictoor my_ppss.yaml sapphire-testnet
    fi
elif [ "$1" = "mainnet" ]; then
    echo -e "${GREEN}✓ Network: MAINNET (sapphire-mainnet)${NC}\n"
    echo -e "${YELLOW}Running on mainnet...${NC}"
    if [ -n "$LOG_FILE" ]; then
        pdr predictoor my_ppss.yaml sapphire-mainnet 2>&1 | tee -a "$LOG_FILE"
    else
    pdr predictoor my_ppss.yaml sapphire-mainnet
    fi
elif [ "$1" = "claim" ]; then
    echo -e "${GREEN}✓ Network: MAINNET (claiming rewards)${NC}\n"
    echo -e "${YELLOW}Claiming OCEAN rewards from mainnet...${NC}"
    pdr claim_OCEAN my_ppss.yaml
elif [ "$1" = "claim-rose" ]; then
    echo -e "${GREEN}✓ Network: MAINNET (claiming rewards)${NC}\n"
    echo -e "${YELLOW}Claiming ROSE rewards from mainnet...${NC}"
    pdr claim_ROSE my_ppss.yaml
elif [ -z "$1" ]; then
    # No argument provided - use default from env or mainnet
    echo -e "${GREEN}✓ Network: ${NETWORK:-sapphire-mainnet}${NC}\n"
    echo -e "${YELLOW}Running on ${NETWORK:-sapphire-mainnet}...${NC}"
    if [ -n "$LOG_FILE" ]; then
        pdr predictoor my_ppss.yaml ${NETWORK:-sapphire-mainnet} 2>&1 | tee -a "$LOG_FILE"
    else
    pdr predictoor my_ppss.yaml ${NETWORK:-sapphire-mainnet}
    fi
else
    # Pass through custom command
    echo -e "${YELLOW}Running custom command: $@${NC}"
    "$@"
fi


