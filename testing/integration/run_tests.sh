#!/bin/bash

# Frontend-Backend Integration Test Runner
# Usage: ./run_tests.sh [options]

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}MAT Integration Test Suite${NC}"
echo -e "${BLUE}========================================${NC}"

# Check if conda environment exists
if ! conda env list | grep -q "^mat "; then
    echo -e "${RED}ERROR: Conda environment 'mat' not found${NC}"
    echo "Please create it first with: conda create -n mat python=3.10"
    exit 1
fi

# Check if backend is running
echo -e "\n${YELLOW}Checking if backend is running...${NC}"
if ! curl -s http://localhost:8080/.well-known/agent.json > /dev/null 2>&1; then
    echo -e "${RED}ERROR: Backend is not running on port 8080${NC}"
    echo "Please start it first with: ./start-mas-ui-with-logs.sh"
    exit 1
fi
echo -e "${GREEN}✓ Backend is running${NC}"

# Check if frontend is running
echo -e "${YELLOW}Checking if frontend is running...${NC}"
if ! curl -s http://localhost:3002 > /dev/null 2>&1; then
    echo -e "${RED}ERROR: Frontend is not running on port 3002${NC}"
    echo "Please start it first with: ./start-mas-ui-with-logs.sh"
    exit 1
fi
echo -e "${GREEN}✓ Frontend is running${NC}"

# Install test dependencies
echo -e "\n${YELLOW}Installing test dependencies...${NC}"
conda run -n mat pip install -q -r testing/integration/requirements.txt

# Install Playwright browsers
echo -e "${YELLOW}Installing Playwright browsers...${NC}"
conda run -n mat playwright install chromium

# Parse command line arguments
TEST_FILTER=""
MARKERS=""
VERBOSE="-v"
HTML_REPORT="--html=reports/integration_test_report.html --self-contained-html"
COVERAGE=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --backend-only)
            MARKERS="-m backend"
            shift
            ;;
        --frontend-only)
            MARKERS="-m frontend"
            shift
            ;;
        --no-e2e)
            MARKERS="-m 'not e2e'"
            shift
            ;;
        --no-slow)
            MARKERS="-m 'not slow'"
            shift
            ;;
        --coverage)
            COVERAGE="--cov=mas_legislative/a2a --cov-report=html --cov-report=term"
            shift
            ;;
        --quiet)
            VERBOSE="-q"
            shift
            ;;
        --filter)
            TEST_FILTER="-k $2"
            shift 2
            ;;
        *)
            echo -e "${RED}Unknown option: $1${NC}"
            exit 1
            ;;
    esac
done

# Create reports directory
mkdir -p reports

# Run tests
echo -e "\n${BLUE}========================================${NC}"
echo -e "${BLUE}Running Integration Tests${NC}"
echo -e "${BLUE}========================================${NC}"

conda run -n mat pytest testing/integration/test_frontend_backend.py \
    $VERBOSE \
    $MARKERS \
    $TEST_FILTER \
    $HTML_REPORT \
    $COVERAGE \
    --tb=short \
    --timeout=300

# Check exit code
if [ $? -eq 0 ]; then
    echo -e "\n${GREEN}========================================${NC}"
    echo -e "${GREEN}✓ ALL TESTS PASSED${NC}"
    echo -e "${GREEN}========================================${NC}"
    echo -e "\n${BLUE}Test report: reports/integration_test_report.html${NC}"
    if [ -n "$COVERAGE" ]; then
        echo -e "${BLUE}Coverage report: htmlcov/index.html${NC}"
    fi
else
    echo -e "\n${RED}========================================${NC}"
    echo -e "${RED}✗ SOME TESTS FAILED${NC}"
    echo -e "${RED}========================================${NC}"
    echo -e "\n${BLUE}Test report: reports/integration_test_report.html${NC}"
    exit 1
fi

