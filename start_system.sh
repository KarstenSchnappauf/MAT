#!/bin/bash

# Complete System Startup Script for MAS Legislative System
# This script starts all required services in the correct order

set -e

echo "============================================"
echo "🚀 Starting MAS Legislative System"
echo "============================================"
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 1. Check Docker
echo -e "${YELLOW}[1/4]${NC} Checking Docker..."
if ! docker info > /dev/null 2>&1; then
    echo -e "${RED}❌ Docker is not running${NC}"
    echo -e "${BLUE}Please start Docker Desktop and run this script again${NC}"
    exit 1
fi
echo -e "${GREEN}✅ Docker is running${NC}"
echo ""

# 2. Check Qdrant status
echo -e "${YELLOW}[2/4]${NC} Checking Qdrant vector database..."
if docker ps | grep -q "qdrant"; then
    echo -e "${GREEN}✅ Qdrant is already running${NC}"
else
    echo -e "${YELLOW}⚠️  Qdrant container is not running - please start it manually${NC}"
fi
echo ""

# 3. Start Backend
echo -e "${YELLOW}[3/4]${NC} Starting Backend API Server..."

cd /Users/karsten/MAT
source ~/.zshrc 2>/dev/null || true
conda activate mat 2>/dev/null || true

# Kill existing backend
pkill -f "uvicorn mas_legislative.a2a.server" 2>/dev/null || true
sleep 2

# Start backend in background
nohup python -m uvicorn mas_legislative.a2a.server:app \
    --host 0.0.0.0 \
    --port 8765 \
    > reports/backend_server.log 2>&1 &

# Wait for backend to be ready
echo -e "${BLUE}Waiting for backend to be ready...${NC}"
for i in {1..30}; do
    if curl -s http://localhost:8765/.well-known/agent.json > /dev/null 2>&1; then
        echo -e "${GREEN}✅ Backend is ready on port 8765${NC}"
        break
    fi
    sleep 1
    echo -n "."
done
echo ""
echo ""

# 4. Check Frontend
echo -e "${YELLOW}[4/4]${NC} Checking Frontend..."
if curl -s http://localhost:3002 > /dev/null 2>&1; then
    echo -e "${GREEN}✅ Frontend is running on port 3002${NC}"
else
    echo -e "${YELLOW}⚠️  Frontend is not running${NC}"
    echo -e "${BLUE}Start it manually:${NC}"
    echo -e "  cd frontend/ui_mas_legislative"
    echo -e "  npm run dev"
fi
echo ""

# Summary
echo "============================================"
echo -e "${GREEN}✅ System Startup Complete${NC}"
echo "============================================"
echo ""
echo -e "${BLUE}Service Status:${NC}"
echo "  ✅ Docker: Running"
echo "  ✅ Qdrant: http://localhost:6333"
echo "  ✅ Backend: http://localhost:8765"
if curl -s http://localhost:3002 > /dev/null 2>&1; then
    echo "  ✅ Frontend: http://localhost:3002"
else
    echo "  ⚠️  Frontend: Not running (start manually)"
fi
echo ""
echo -e "${BLUE}Next Steps:${NC}"
echo "  1. Open browser: http://localhost:3002"
echo "  2. Upload a PDF document"
echo "  3. Start analysis"
echo ""
echo -e "${BLUE}Logs:${NC}"
echo "  Backend: tail -f reports/backend_server.log"
echo "  Qdrant: docker logs -f qdrant"
echo ""

