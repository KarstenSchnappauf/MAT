#!/bin/bash

# Start MAS Legislative UI + Backend with VISIBLE CLI LOGS
# Usage: ./start-mas-ui-with-logs.sh

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}MAS Legislative UI + Backend (with CLI Logs)${NC}"
echo -e "${BLUE}========================================${NC}"

# Check conda environment
if ! conda env list | grep -q "^mat "; then
    echo "ERROR: Conda environment 'mat' not found"
    echo "Please create it first with: conda create -n mat python=3.10"
    exit 1
fi

# Start frontend in background (no need to see Next.js logs)
echo -e "\n${GREEN}Starting Next.js Frontend...${NC}"
cd frontend/ui_mas_legislative

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo "Installing frontend dependencies..."
    npm install
fi

# Start dev server in background
nohup npm run dev -- -p 3002 > /tmp/frontend.log 2>&1 &
FRONTEND_PID=$!

cd ../..

echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}MAS UI Integration Running!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo "Backend:  http://localhost:8080"
echo "Frontend: http://localhost:3000"
echo "          http://192.168.2.102:3002"
echo ""
echo -e "${YELLOW}⚠️  Backend will run in FOREGROUND - you'll see all CLI logs here!${NC}"
echo -e "${YELLOW}⚠️  Press Ctrl+C to stop both servers${NC}"
echo ""
echo -e "${GREEN}Starting A2A Backend Server...${NC}"
echo ""

# Trap Ctrl+C and cleanup
trap "echo ''; echo 'Stopping servers...'; kill $FRONTEND_PID 2>/dev/null; exit" INT TERM

# Start backend in FOREGROUND (so we see all CLI logs)
conda run -n mat python -m mas_legislative.a2a.server


