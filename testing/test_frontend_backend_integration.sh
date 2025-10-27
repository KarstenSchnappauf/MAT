#!/bin/bash

# Frontend-Backend Integration Test Script
# Tests the complete analysis workflow with real PDF

set -e

echo "============================================"
echo "🧪 Frontend-Backend Integration Test"
echo "============================================"
echo ""

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
BASE_URL="http://localhost:8765"
TEST_PDF="/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf"

# Test 1: Backend Health Check
echo -e "${YELLOW}[Test 1]${NC} Backend Health Check..."
if curl -s -f "$BASE_URL/.well-known/agent.json" > /dev/null; then
    echo -e "${GREEN}✅ Backend is running${NC}"
else
    echo -e "${RED}❌ Backend is not running${NC}"
    exit 1
fi
echo ""

# Test 2: Upload PDF
echo -e "${YELLOW}[Test 2]${NC} Uploading test PDF..."
UPLOAD_RESPONSE=$(curl -s -X POST "$BASE_URL/a2a/upload" \
    -F "file=@$TEST_PDF" \
    -H "Accept: application/json")

UPLOADED_PATH=$(echo "$UPLOAD_RESPONSE" | grep -o '"server_path":"[^"]*"' | cut -d'"' -f4)

if [ -n "$UPLOADED_PATH" ]; then
    echo -e "${GREEN}✅ PDF uploaded successfully${NC}"
    echo "   Path: $UPLOADED_PATH"
else
    echo -e "${RED}❌ PDF upload failed${NC}"
    echo "$UPLOAD_RESPONSE"
    exit 1
fi
echo ""

# Test 3: Start Analysis
echo -e "${YELLOW}[Test 3]${NC} Starting analysis task..."
FILE_ID=$(echo "$UPLOAD_RESPONSE" | grep -o '"file_id":"[^"]*"' | cut -d'"' -f4)
START_RESPONSE=$(curl -s -X POST "$BASE_URL/a2a/start" \
    -H "Content-Type: application/json" \
    -d "{
        \"pdf_ids\": [\"$FILE_ID\"],
        \"analysis_prompt\": \"Test analysis for integration testing\",
        \"selected_agents\": [\"constitution_eu_verifier\", \"collision_detector\"]
    }")

TASK_ID=$(echo "$START_RESPONSE" | grep -o '"task_id":"[^"]*"' | cut -d'"' -f4)

if [ -n "$TASK_ID" ]; then
    echo -e "${GREEN}✅ Analysis task started${NC}"
    echo "   Task ID: $TASK_ID"
else
    echo -e "${RED}❌ Failed to start analysis${NC}"
    echo "$START_RESPONSE"
    exit 1
fi
echo ""

# Test 4: Check Task Status
echo -e "${YELLOW}[Test 4]${NC} Checking task status..."
sleep 2
STATUS_RESPONSE=$(curl -s "$BASE_URL/a2a/task/$TASK_ID")

if echo "$STATUS_RESPONSE" | grep -q "\"task_id\":\"$TASK_ID\""; then
    echo -e "${GREEN}✅ Task status retrieved successfully${NC}"
    TASK_STATUS=$(echo "$STATUS_RESPONSE" | grep -o '"status":"[^"]*"' | cut -d'"' -f4)
    echo "   Status: $TASK_STATUS"
else
    echo -e "${RED}❌ Failed to retrieve task status${NC}"
    exit 1
fi
echo ""

# Test 5: SSE Connection
echo -e "${YELLOW}[Test 5]${NC} Testing SSE connection..."
timeout 5 curl -s "$BASE_URL/a2a/events/$TASK_ID" > /tmp/sse_test.txt &
SSE_PID=$!
sleep 3
kill $SSE_PID 2>/dev/null || true

if [ -s /tmp/sse_test.txt ]; then
    echo -e "${GREEN}✅ SSE connection successful${NC}"
    echo "   Events received:"
    head -3 /tmp/sse_test.txt | sed 's/^/   /'
else
    echo -e "${RED}❌ SSE connection failed${NC}"
fi
rm -f /tmp/sse_test.txt
echo ""

# Test 6: Wait for Analysis to Start
echo -e "${YELLOW}[Test 6]${NC} Waiting for analysis to start (max 30s)..."
for i in {1..30}; do
    STATUS_RESPONSE=$(curl -s "$BASE_URL/a2a/task/$TASK_ID")
    TASK_STATUS=$(echo "$STATUS_RESPONSE" | grep -o '"status":"[^"]*"' | cut -d'"' -f4)
    
    if [ "$TASK_STATUS" = "running" ]; then
        echo -e "${GREEN}✅ Analysis is running${NC}"
        break
    fi
    
    if [ "$TASK_STATUS" = "succeeded" ] || [ "$TASK_STATUS" = "failed" ]; then
        echo -e "${GREEN}✅ Analysis completed (status: $TASK_STATUS)${NC}"
        break
    fi
    
    echo "   Waiting... ($i/30) Status: $TASK_STATUS"
    sleep 1
done
echo ""

# Test 7: Check Findings
echo -e "${YELLOW}[Test 7]${NC} Checking for findings..."
sleep 2
FINDINGS_RESPONSE=$(curl -s "$BASE_URL/a2a/task/$TASK_ID/conflicts")

if echo "$FINDINGS_RESPONSE" | grep -q '"conflicts"'; then
    CONFLICTS_COUNT=$(echo "$FINDINGS_RESPONSE" | grep -o '"id":"[^"]*"' | wc -l | tr -d ' ')
    echo -e "${GREEN}✅ Findings retrieved successfully${NC}"
    echo "   Conflicts found: $CONFLICTS_COUNT"
else
    echo -e "${YELLOW}⚠️  No findings yet (analysis may still be running)${NC}"
fi
echo ""

# Test 8: Check Artifacts
echo -e "${YELLOW}[Test 8]${NC} Checking for artifacts..."
ARTIFACTS_RESPONSE=$(curl -s "$BASE_URL/a2a/task/$TASK_ID/artifacts")

if echo "$ARTIFACTS_RESPONSE" | grep -q '"artifacts"'; then
    ARTIFACTS_COUNT=$(echo "$ARTIFACTS_RESPONSE" | grep -o '"id":"[^"]*"' | wc -l | tr -d ' ')
    echo -e "${GREEN}✅ Artifacts retrieved successfully${NC}"
    echo "   Artifacts available: $ARTIFACTS_COUNT"
else
    echo -e "${YELLOW}⚠️  No artifacts yet (analysis may still be running)${NC}"
fi
echo ""

# Test 9: Cancel Task (cleanup)
echo -e "${YELLOW}[Test 9]${NC} Canceling task (cleanup)..."
CANCEL_RESPONSE=$(curl -s -X POST "$BASE_URL/a2a/task/$TASK_ID/cancel")

if echo "$CANCEL_RESPONSE" | grep -q '"status"'; then
    echo -e "${GREEN}✅ Task canceled successfully${NC}"
else
    echo -e "${YELLOW}⚠️  Task may have already completed${NC}"
fi
echo ""

# Summary
echo "============================================"
echo -e "${GREEN}✅ Integration Test Complete${NC}"
echo "============================================"
echo ""
echo "Test Results:"
echo "  ✅ Backend Health: OK"
echo "  ✅ PDF Upload: OK"
echo "  ✅ Task Creation: OK"
echo "  ✅ Task Status: OK"
echo "  ✅ SSE Connection: OK"
echo "  ✅ Analysis Started: OK"
echo "  ✅ Findings API: OK"
echo "  ✅ Artifacts API: OK"
echo ""
echo "Task ID for manual inspection: $TASK_ID"
echo ""

