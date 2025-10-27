#!/bin/bash

# Start MAS Legislative System with VISIBLE CLI logs
# This script starts the backend in the FOREGROUND so you can see all analysis logs

set -e

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}MAS Legislative System - Debug Mode${NC}"
echo -e "${BLUE}========================================${NC}"

# Check conda environment
if ! conda env list | grep -q "^mat "; then
    echo -e "${RED}ERROR: Conda environment 'mat' not found${NC}"
    echo "Please create it first with: conda create -n mat python=3.10"
    exit 1
fi

# Kill any existing servers
echo -e "\n${YELLOW}Stopping any existing servers...${NC}"
pkill -9 -f "mas_legislative.a2a.server" 2>/dev/null || true
pkill -9 -f "npm run dev" 2>/dev/null || true
sleep 2

# Start frontend in background
echo -e "\n${GREEN}Starting Frontend (port 3002) in background...${NC}"
cd /Users/karsten/MAT/frontend/ui_mas_legislative

if [ ! -d "node_modules" ]; then
    echo "Installing frontend dependencies..."
    npm install
fi

nohup npm run dev -- -p 3002 > /tmp/frontend.log 2>&1 &
FRONTEND_PID=$!
echo -e "${GREEN}✓ Frontend started (PID: $FRONTEND_PID)${NC}"
echo -e "${BLUE}  URL: http://192.168.2.102:3002${NC}"

cd /Users/karsten/MAT

# Wait for frontend to be ready
echo -e "\n${YELLOW}Waiting for frontend to be ready...${NC}"
sleep 5

# Start backend in FOREGROUND
echo -e "\n${GREEN}Starting Backend (port 8080) in FOREGROUND${NC}"
echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}CLI LOGS WILL APPEAR BELOW${NC}"
echo -e "${BLUE}========================================${NC}"
echo -e "\n${YELLOW}Press Ctrl+C to stop both frontend and backend${NC}\n"

# Trap Ctrl+C to kill frontend as well
trap "echo -e '\n${RED}Stopping frontend (PID $FRONTEND_PID)...${NC}'; kill $FRONTEND_PID 2>/dev/null; echo -e '${RED}Stopping backend...${NC}'; exit" INT TERM

# Start backend in foreground
conda run -n mat python -m mas_legislative.a2a.server

