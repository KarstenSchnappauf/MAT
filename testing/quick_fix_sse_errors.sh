#!/bin/bash

# Quick Fix Script for SSE Connection Errors
# Clears old localStorage and restarts services

echo "============================================"
echo "🔧 Quick Fix: SSE Connection Errors"
echo "============================================"
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Step 1: Check if backend is running
echo -e "${YELLOW}[Step 1/4]${NC} Checking backend status..."
if curl -s -f http://localhost:8765/.well-known/agent.json > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Backend is running${NC}"
else
    echo -e "${RED}❌ Backend is not running${NC}"
    echo -e "${BLUE}Starting backend...${NC}"
    
    cd /Users/karsten/MAT
    source ~/.zshrc
    conda activate mat 2>/dev/null || true
    
    # Kill any existing backend process
    pkill -f "uvicorn mas_legislative.a2a.server:app" 2>/dev/null || true
    sleep 2
    
    # Start backend in background
    nohup python -m uvicorn mas_legislative.a2a.server:app --host 0.0.0.0 --port 8765 > reports/backend_server.log 2>&1 &
    
    echo -e "${BLUE}Waiting for backend to start (5 seconds)...${NC}"
    sleep 5
    
    # Verify
    if curl -s -f http://localhost:8765/.well-known/agent.json > /dev/null 2>&1; then
        echo -e "${GREEN}✅ Backend started successfully${NC}"
    else
        echo -e "${RED}❌ Failed to start backend${NC}"
        exit 1
    fi
fi
echo ""

# Step 2: Check frontend
echo -e "${YELLOW}[Step 2/4]${NC} Checking frontend status..."
if curl -s -f http://localhost:3002 > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Frontend is running${NC}"
else
    echo -e "${YELLOW}⚠️  Frontend is not running${NC}"
    echo -e "${BLUE}Tip: Start frontend with: cd frontend/ui_mas_legislative && npm run dev${NC}"
fi
echo ""

# Step 3: Instructions for clearing localStorage
echo -e "${YELLOW}[Step 3/4]${NC} Clearing localStorage..."
echo ""
echo -e "${BLUE}📋 Please follow these steps in your browser:${NC}"
echo ""
echo -e "  ${GREEN}1.${NC} Open your browser to: http://localhost:3002"
echo -e "  ${GREEN}2.${NC} Press F12 (or Cmd+Option+I on Mac) to open Developer Tools"
echo -e "  ${GREEN}3.${NC} Go to the 'Console' tab"
echo -e "  ${GREEN}4.${NC} Paste and execute this command:"
echo ""
echo -e "     ${YELLOW}localStorage.clear(); location.reload()${NC}"
echo ""
echo -e "  ${GREEN}5.${NC} Press Enter"
echo ""
echo -e "${BLUE}Alternative (easier):${NC}"
echo -e "  Open: ${GREEN}http://localhost:3002/clear-storage.html${NC}"
echo -e "  Click: ${GREEN}'Clear All Storage'${NC}"
echo ""
read -p "Press Enter after clearing localStorage..."
echo ""

# Step 4: Verification
echo -e "${YELLOW}[Step 4/4]${NC} Running verification tests..."
echo ""

# Test backend health
echo -e "Testing backend health..."
HEALTH_CHECK=$(curl -s -w "%{http_code}" http://localhost:8765/.well-known/agent.json -o /dev/null)
if [ "$HEALTH_CHECK" = "200" ]; then
    echo -e "${GREEN}✅ Backend health check: OK${NC}"
else
    echo -e "${RED}❌ Backend health check: FAILED (Status: $HEALTH_CHECK)${NC}"
fi

# Check backend logs for recent 404s
echo -e "Checking for recent 404 errors..."
RECENT_404S=$(tail -20 /Users/karsten/MAT/reports/backend_server.log 2>/dev/null | grep "404 Not Found" | wc -l | tr -d ' ')
if [ "$RECENT_404S" -gt 0 ]; then
    echo -e "${YELLOW}⚠️  Found ${RECENT_404S} recent 404 errors (may be from before fix)${NC}"
else
    echo -e "${GREEN}✅ No recent 404 errors${NC}"
fi

echo ""
echo "============================================"
echo -e "${GREEN}✅ Quick Fix Complete${NC}"
echo "============================================"
echo ""
echo -e "${BLUE}Next Steps:${NC}"
echo "  1. Reload your browser page (Cmd+R or F5)"
echo "  2. Upload a new PDF"
echo "  3. Start a new analysis"
echo "  4. Verify: No SSE connection errors in console"
echo ""
echo -e "${BLUE}Expected Console Output:${NC}"
echo "  [Init] No saved task, starting fresh"
echo "  (or)"
echo "  ✅ Task tsk_xxx validated successfully"
echo "  [SSE] Task validated, connecting to..."
echo "  [SSE] Connected to task tsk_xxx"
echo ""
echo -e "${GREEN}If you still see errors, check:${NC}"
echo "  - Browser console for detailed errors"
echo "  - Backend logs: tail -f /Users/karsten/MAT/reports/backend_server.log"
echo ""
echo -e "${YELLOW}Documentation:${NC} Docs/HOLISTIC_BUG_FIX_COMPLETE.md"
echo ""

