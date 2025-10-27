#!/bin/bash

# Stop MAS Legislative UI + Backend Integration
# Usage: ./stop-mas-ui.sh

# Colors for output
RED='\033[0;31m'
YELLOW='\033[1;33m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}Stopping MAS Legislative UI + Backend${NC}"
echo -e "${BLUE}========================================${NC}"

# Function to kill processes by port
kill_by_port() {
    local port=$1
    local service_name=$2
    
    echo -e "\n${YELLOW}Stopping $service_name (port $port)...${NC}"
    
    # Find processes using the port
    local pids=$(lsof -nP -t -iTCP:$port -sTCP:LISTEN -u "${USER}" 2>/dev/null | sort -u)
    
    if [ -n "$pids" ]; then
        echo "Found processes on port $port: $pids"
        for pid in $pids; do
            if should_skip_pid "$pid"; then
                continue
            fi
            echo "Killing process $pid"
            kill -TERM $pid 2>/dev/null || true
        done
        
        # Wait a bit for graceful shutdown
        sleep 2
        
        # Force kill if still running
        for pid in $pids; do
            if should_skip_pid "$pid"; then
                continue
            fi
            if kill -0 $pid 2>/dev/null; then
                echo "Force killing process $pid"
                kill -KILL $pid 2>/dev/null || true
            fi
        done
        
        echo -e "${GREEN}✓ $service_name stopped${NC}"
    else
        echo -e "${YELLOW}No $service_name process found on port $port${NC}"
    fi
}

# Function to kill processes by name pattern
kill_by_pattern() {
    local pattern=$1
    local service_name=$2
    
    echo -e "\n${YELLOW}Stopping $service_name processes...${NC}"
    
    # Find processes matching the pattern
    local pids=$(pgrep -f "$pattern" 2>/dev/null)
    
    if [ -n "$pids" ]; then
        echo "Found $service_name processes: $pids"
        for pid in $pids; do
            if should_skip_pid "$pid"; then
                continue
            fi
            echo "Killing process $pid"
            kill -TERM $pid 2>/dev/null || true
        done
        
        # Wait a bit for graceful shutdown
        sleep 2
        
        # Force kill if still running
        for pid in $pids; do
            if should_skip_pid "$pid"; then
                continue
            fi
            if kill -0 $pid 2>/dev/null; then
                echo "Force killing process $pid"
                kill -KILL $pid 2>/dev/null || true
            fi
        done
        
        echo -e "${GREEN}✓ $service_name processes stopped${NC}"
    else
        echo -e "${YELLOW}No $service_name processes found${NC}"
    fi
}

# Determine if a PID belongs to the MAS project
is_project_process() {
    local cmd=$1
    local args=$2

    local project_patterns=(
        "$PROJECT_ROOT"
        "mas_legislative"
        "mas-ui"
        "mas_backend"
        "next-server"
    )

    for pattern in "${project_patterns[@]}"; do
        if [[ "$cmd" == *"$pattern"* || "$args" == *"$pattern"* ]]; then
            return 0
        fi
    done

    return 1
}

# Determine if a PID should be skipped (e.g., Docker Desktop)
should_skip_pid() {
    local pid=$1

    if ! kill -0 "$pid" 2>/dev/null; then
        return 1
    fi

    local cmd args
    cmd=$(ps -p "$pid" -o comm= 2>/dev/null)
    args=$(ps -p "$pid" -o args= 2>/dev/null)

    local skip_patterns=(
        "com.docker"
        "Docker Desktop"
        "vpnkit"
        "hyperkit"
        "dockerd"
        "docker-desktop"
    )

    for pattern in "${skip_patterns[@]}"; do
        if [[ "$cmd" == *"$pattern"* || "$args" == *"$pattern"* ]]; then
            echo -e "${YELLOW}Skipping PID $pid ($cmd) to avoid interrupting Docker Desktop${NC}"
            return 0
        fi
    done

    if ! is_project_process "$cmd" "$args"; then
        echo -e "${YELLOW}Skipping PID $pid ($cmd) — not identified as MAS service${NC}"
        return 0
    fi

    return 1
}

# Stop backend server (port 8080)
kill_by_port 8080 "Backend Server"

# Stop frontend server (port 3000)
kill_by_port 3000 "Frontend Server"

# Stop any remaining Python processes related to MAS
kill_by_pattern "mas_legislative" "MAS Python processes"

# Stop any remaining Node.js processes related to the frontend
kill_by_pattern "next-server" "Next.js processes"

# Stop any conda processes running in mat environment
echo -e "\n${YELLOW}Checking for conda mat environment processes...${NC}"
conda_pids=$(pgrep -f "conda.*mat" 2>/dev/null)
if [ -n "$conda_pids" ]; then
    echo "Found conda mat processes: $conda_pids"
    for pid in $conda_pids; do
        # Only kill if it's related to our services
        if ps -p $pid -o args= | grep -q "mas_legislative\|python.*server"; then
            echo "Killing conda process $pid"
            kill -TERM $pid 2>/dev/null || true
        fi
    done
    echo -e "${GREEN}✓ Conda processes stopped${NC}"
else
    echo -e "${YELLOW}No conda mat processes found${NC}"
fi

# Clean up any remaining processes that might be hanging
echo -e "\n${YELLOW}Cleaning up any remaining processes...${NC}"

# Kill any processes that might be using our ports
for port in 3000 8080; do
    remaining_pids=$(lsof -nP -t -iTCP:$port -sTCP:LISTEN -u "${USER}" 2>/dev/null | sort -u)
    if [ -n "$remaining_pids" ]; then
        echo "Force killing remaining processes on port $port: $remaining_pids"
        for pid in $remaining_pids; do
            if should_skip_pid "$pid"; then
                continue
            fi
            kill -KILL $pid 2>/dev/null || true
        done
    fi
done

# Final verification
echo -e "\n${BLUE}========================================${NC}"
echo -e "${BLUE}Verification${NC}"
echo -e "${BLUE}========================================${NC}"

# Check if ports are free
backend_free=true
frontend_free=true

if lsof -ti:8080 >/dev/null 2>&1; then
    echo -e "${RED}✗ Backend port 8080 is still in use${NC}"
    backend_free=false
else
    echo -e "${GREEN}✓ Backend port 8080 is free${NC}"
fi

if lsof -ti:3000 >/dev/null 2>&1; then
    echo -e "${RED}✗ Frontend port 3000 is still in use${NC}"
    frontend_free=false
else
    echo -e "${GREEN}✓ Frontend port 3000 is free${NC}"
fi

echo ""
if [ "$backend_free" = true ] && [ "$frontend_free" = true ]; then
    echo -e "${GREEN}========================================${NC}"
    echo -e "${GREEN}All MAS services stopped successfully!${NC}"
    echo -e "${GREEN}========================================${NC}"
    exit 0
else
    echo -e "${RED}========================================${NC}"
    echo -e "${RED}Some services may still be running${NC}"
    echo -e "${RED}========================================${NC}"
    echo ""
    echo "You may need to manually kill remaining processes:"
    echo "  lsof -ti:8080 | xargs kill -9"
    echo "  lsof -ti:3000 | xargs kill -9"
    exit 1
fi
