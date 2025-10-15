#!/bin/bash

# Start MAS Legislative UI + Backend Integration
# Usage: ./start-mas-ui.sh

set -e

# Colors for output
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}MAS Legislative UI + Backend Integration${NC}"
echo -e "${BLUE}========================================${NC}"

# Check conda environment
if ! conda env list | grep -q "^mat "; then
    echo "ERROR: Conda environment 'mat' not found"
    echo "Please create it first with: conda create -n mat python=3.10"
    exit 1
fi

# Start backend in background
echo -e "\n${GREEN}Starting A2A Backend Server...${NC}"
conda run -n mat python -m mas_legislative.a2a.server &
BACKEND_PID=$!

# Wait for backend to start
echo "Waiting for backend to be ready..."
sleep 3

# Check if backend is running
if ! curl -s http://localhost:8080/.well-known/agent.json > /dev/null 2>&1; then
    echo "WARNING: Backend may not be ready yet. Continuing..."
fi

# Start frontend
echo -e "\n${GREEN}Starting Next.js Frontend...${NC}"
cd frontend/ui_mas_legislative

# Check if node_modules exists
if [ ! -d "node_modules" ]; then
    echo "Installing frontend dependencies..."
    npm install
fi

# Start dev server
npm run dev &
FRONTEND_PID=$!

echo -e "\n${GREEN}========================================${NC}"
echo -e "${GREEN}MAS UI Integration Running!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo "Backend:  http://localhost:8080"
echo "Frontend: http://localhost:3000"
echo ""
echo "Press Ctrl+C to stop both servers"
echo ""

# Trap Ctrl+C and cleanup
trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; exit" INT TERM

# Wait for both processes
wait

