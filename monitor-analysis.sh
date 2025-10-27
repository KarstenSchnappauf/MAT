#!/bin/bash

# Monitor MAS Legislative Analysis Logs in Real-Time
# Usage: ./monitor-analysis.sh

LOG_DIR="/Users/karsten/MAT/reports"
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
MAGENTA='\033[0;35m'
NC='\033[0m' # No Color

echo -e "${BLUE}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║     📊 MAS Legislative Analysis Monitor                     ║${NC}"
echo -e "${BLUE}╚══════════════════════════════════════════════════════════════╝${NC}"

# Ensure log directory exists
mkdir -p "$LOG_DIR"

# Function to watch for new log files
watch_for_analysis() {
    echo -e "\n${YELLOW}⏳ Waiting for analysis to start...${NC}"
    echo -e "${CYAN}Monitoring: ${LOG_DIR}${NC}\n"
    
    # Get initial file list
    INITIAL_FILES=$(ls -1 "$LOG_DIR"/analysis_*.log 2>/dev/null | wc -l)
    
    while true; do
        # Check for new files
        CURRENT_FILES=$(ls -1 "$LOG_DIR"/analysis_*.log 2>/dev/null | wc -l)
        
        if [ "$CURRENT_FILES" -gt "$INITIAL_FILES" ]; then
            # New analysis started
            LATEST_LOG=$(ls -t "$LOG_DIR"/analysis_*.log 2>/dev/null | head -n 1)
            if [ -n "$LATEST_LOG" ]; then
                TASK_ID=$(basename "$LATEST_LOG" | sed 's/analysis_\(.*\)\.log/\1/')
                echo -e "${GREEN}✅ New analysis detected!${NC}"
                echo -e "${CYAN}Task ID: ${TASK_ID}${NC}"
                echo -e "${CYAN}Log file: $(basename "$LATEST_LOG")${NC}\n"
                echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}"
                echo -e "${BLUE}                    📋 LIVE LOGS START HERE                     ${NC}"
                echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}\n"
                
                # Tail the log file
                tail -f "$LATEST_LOG"
                break
            fi
        fi
        
        # Also check if there's already a running analysis
        if [ "$INITIAL_FILES" -gt 0 ]; then
            LATEST_LOG=$(ls -t "$LOG_DIR"/analysis_*.log 2>/dev/null | head -n 1)
            if [ -n "$LATEST_LOG" ]; then
                # Check if file is being written to (modified in last 10 seconds)
                if [ "$(uname)" = "Darwin" ]; then
                    # macOS
                    LAST_MODIFIED=$(stat -f %m "$LATEST_LOG")
                else
                    # Linux
                    LAST_MODIFIED=$(stat -c %Y "$LATEST_LOG")
                fi
                CURRENT_TIME=$(date +%s)
                TIME_DIFF=$((CURRENT_TIME - LAST_MODIFIED))
                
                if [ "$TIME_DIFF" -lt 10 ]; then
                    TASK_ID=$(basename "$LATEST_LOG" | sed 's/analysis_\(.*\)\.log/\1/')
                    echo -e "${GREEN}✅ Active analysis found!${NC}"
                    echo -e "${CYAN}Task ID: ${TASK_ID}${NC}"
                    echo -e "${CYAN}Log file: $(basename "$LATEST_LOG")${NC}\n"
                    echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}"
                    echo -e "${BLUE}                    📋 LIVE LOGS (ONGOING)                      ${NC}"
                    echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}\n"
                    
                    # Show last 20 lines first, then tail
                    tail -n 20 "$LATEST_LOG"
                    echo -e "\n${YELLOW}─────────────────────────────────────────────────────────────────${NC}\n"
                    tail -f "$LATEST_LOG"
                    break
                fi
            fi
        fi
        
        # Wait a bit before checking again
        sleep 2
    done
}

# Function to list recent analyses
list_recent() {
    echo -e "\n${CYAN}Recent analyses:${NC}"
    ls -lht "$LOG_DIR"/analysis_*.log 2>/dev/null | head -5 | while read -r line; do
        echo -e "  ${YELLOW}•${NC} $line"
    done
}

# Check if user wants to watch a specific task
if [ -n "$1" ]; then
    TASK_ID="$1"
    LOG_FILE="$LOG_DIR/analysis_${TASK_ID}.log"
    
    if [ -f "$LOG_FILE" ]; then
        echo -e "${GREEN}✅ Found log for Task ID: ${TASK_ID}${NC}\n"
        echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}"
        echo -e "${BLUE}                    📋 ANALYSIS LOGS                            ${NC}"
        echo -e "${BLUE}════════════════════════════════════════════════════════════════${NC}\n"
        tail -f "$LOG_FILE"
    else
        echo -e "${RED}❌ No log file found for Task ID: ${TASK_ID}${NC}"
        list_recent
        exit 1
    fi
else
    # No task ID provided, watch for new analyses
    list_recent
    watch_for_analysis
fi

