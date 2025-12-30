#!/bin/bash
# Ocean Predictoor Dashboard Launcher
# This script runs the dashboard for mainnet, testnet, or simulation

# Get the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${GREEN}================================${NC}"
echo -e "${GREEN}Ocean Predictoor Dashboard${NC}"
echo -e "${GREEN}================================${NC}\n"

# Check if argument is provided
if [ -z "$1" ]; then
    echo -e "${RED}Error: Network argument required!${NC}"
    echo -e "${YELLOW}Usage:${NC}"
    echo -e "  $0 mainnet    - Run dashboard for Sapphire Mainnet"
    echo -e "  $0 testnet    - Run dashboard for Sapphire Testnet"
    echo -e "  $0 sim        - Run dashboard for simulation results"
    echo ""
    echo -e "${YELLOW}Example:${NC}"
    echo -e "  $0 mainnet"
    exit 1
fi

# Activate virtual environment
if [ -f "venv/Scripts/activate" ]; then
    echo -e "${YELLOW}Activating virtual environment...${NC}"
    source venv/Scripts/activate
elif [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
else
    echo -e "${RED}Error: Virtual environment not found!${NC}"
    echo -e "${YELLOW}  Create a virtual environment first:${NC}"
    echo -e "${YELLOW}    python -m venv venv${NC}"
    exit 1
fi

# Set PATH if not already set
export PATH="$PATH:."

# Determine command and network based on argument
COMMAND_ARG=$(echo "$1" | tr '[:upper:]' '[:lower:]')
PPSS_FILE="${3:-./my_ppss.yaml}"

# Handle "pull" command
if [ "$COMMAND_ARG" = "pull" ]; then
    if [ -z "$2" ]; then
        echo -e "${RED}Error: Network argument required for 'pull' command!${NC}"
        echo -e "${YELLOW}Usage: $0 pull <mainnet|testnet> [ppss_file]${NC}"
        echo -e "${YELLOW}Example: $0 pull mainnet${NC}"
        exit 1
    fi
    
    NETWORK_ARG=$(echo "$2" | tr '[:upper:]' '[:lower:]')
    case "$NETWORK_ARG" in
        mainnet)
            NETWORK="sapphire-mainnet"
            ;;
        testnet)
            NETWORK="sapphire-testnet"
            ;;
        *)
            echo -e "${RED}Error: Invalid network '${2}'${NC}"
            echo -e "${YELLOW}Valid options: mainnet, testnet${NC}"
            exit 1
            ;;
    esac
    
    # Check if PPSS file exists
    if [ ! -f "$PPSS_FILE" ]; then
        echo -e "${RED}Error: PPSS file not found: ${PPSS_FILE}${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}Fetching data from ${NETWORK}...${NC}"
    echo -e "${BLUE}Config: ${PPSS_FILE}${NC}"
    echo ""
    echo -e "${YELLOW}This may take a while depending on how much data needs to be fetched...${NC}"
    echo ""
    
    # Run ETL update
    pdr lake etl update "$PPSS_FILE" "$NETWORK"
    EXIT_CODE=$?
    
    if [ $EXIT_CODE -eq 0 ]; then
        echo ""
        echo -e "${GREEN}Data fetch completed successfully!${NC}"
        echo -e "${YELLOW}You can now run the dashboard with:${NC}"
        echo -e "${YELLOW}  $0 ${NETWORK_ARG}${NC}"
    else
        echo ""
        echo -e "${RED}Data fetch failed with exit code ${EXIT_CODE}${NC}"
    fi
    
    exit $EXIT_CODE
fi

# Handle dashboard commands
NETWORK_ARG="$COMMAND_ARG"
case "$NETWORK_ARG" in
    mainnet)
        NETWORK="sapphire-mainnet"
        echo -e "${BLUE}Network: ${NETWORK}${NC}"
        ;;
    testnet)
        NETWORK="sapphire-testnet"
        echo -e "${BLUE}Network: ${NETWORK}${NC}"
        ;;
    sim|simulation)
        echo -e "${BLUE}Mode: Simulation Results${NC}"
        echo -e "${YELLOW}Note: This will show simulation results from sim_state folder${NC}"
        echo -e "${YELLOW}  Make sure you have run simulations first:${NC}"
        echo -e "${YELLOW}  pdr sim ${PPSS_FILE}${NC}"
        echo ""
        echo -e "${GREEN}Starting simulation plots dashboard...${NC}"
        pdr sim_plots
        exit $?
        ;;
    *)
        echo -e "${RED}Error: Invalid command '${1}'${NC}"
        echo -e "${YELLOW}Valid options: pull, mainnet, testnet, sim${NC}"
        exit 1
        ;;
esac

# Check if PPSS file exists
if [ ! -f "$PPSS_FILE" ]; then
    echo -e "${RED}Error: PPSS file not found: ${PPSS_FILE}${NC}"
    echo -e "${YELLOW}  Create ${PPSS_FILE} or specify a different file:${NC}"
    echo -e "${YELLOW}    $0 ${NETWORK_ARG} /path/to/your_ppss.yaml${NC}"
    exit 1
fi

# Check if lake data exists
LAKE_DIR=$(grep -A 1 "lake_ss:" "$PPSS_FILE" | grep "lake_dir:" | awk '{print $2}' | tr -d '"' || echo "lake_data")
if [ ! -d "$LAKE_DIR" ]; then
    echo -e "${YELLOW}Warning: Lake directory not found: ${LAKE_DIR}${NC}"
    echo -e "${YELLOW}  Run ETL first to fetch data:${NC}"
    echo -e "${YELLOW}    pdr lake etl update ${PPSS_FILE} ${NETWORK}${NC}"
    echo ""
    read -p "Continue anyway? (y/n) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

echo ""
echo -e "${GREEN}Starting dashboard...${NC}"
echo -e "${GREEN}Network: ${NETWORK}${NC}"
echo -e "${GREEN}Config: ${PPSS_FILE}${NC}"
echo ""
echo -e "${YELLOW}The dashboard will open in your browser.${NC}"
echo -e "${YELLOW}Press Ctrl+C to stop the dashboard.${NC}"
echo ""

# Run the dashboard
pdr dashboard "$PPSS_FILE" "$NETWORK"

exit $?

