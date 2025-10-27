#!/bin/bash

# Watch Analysis Logs in Real-Time
# Usage: ./watch-analysis-logs.sh [task_id]

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}MAT Analysis Logs - Real-Time Viewer${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Check if task_id is provided
if [ -n "$1" ]; then
    TASK_ID="$1"
    LOG_FILE="reports/analysis_${TASK_ID}.log"
    
    if [ -f "$LOG_FILE" ]; then
        echo -e "${GREEN}Watching logs for task: ${TASK_ID}${NC}"
        echo -e "${YELLOW}Log file: ${LOG_FILE}${NC}"
        echo ""
        tail -f "$LOG_FILE"
    else
        echo -e "${YELLOW}Log file not found: ${LOG_FILE}${NC}"
        echo ""
        echo "Available analysis logs:"
        ls -lht reports/analysis_*.log 2>/dev/null | head -5 || echo "  No analysis logs found"
        exit 1
    fi
else
    # Find most recent analysis log
    LATEST_LOG=$(ls -t reports/analysis_*.log 2>/dev/null | head -1)
    
    if [ -n "$LATEST_LOG" ]; then
        TASK_ID=$(basename "$LATEST_LOG" | sed 's/analysis_\(.*\)\.log/\1/')
        echo -e "${GREEN}Watching latest analysis: ${TASK_ID}${NC}"
        echo -e "${YELLOW}Log file: ${LATEST_LOG}${NC}"
        echo ""
        tail -f "$LATEST_LOG"
    else
        echo -e "${YELLOW}No analysis logs found in reports/ directory${NC}"
        echo ""
        echo "Start an analysis via the frontend first!"
        exit 1
    fi
fi

