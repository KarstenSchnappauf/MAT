#!/bin/bash
# Test 1: File Upload + Analysis Start

set -e

BASE_URL="http://localhost:8080"
TEST_PDF="/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf"

echo "=== Test 1: File Upload + Analysis Start ==="

# Step 1: Upload file
echo "Step 1: Uploading test PDF..."
UPLOAD_RESPONSE=$(curl -s -F "file=@$TEST_PDF" "$BASE_URL/a2a/upload")
echo "Upload response: $UPLOAD_RESPONSE"

FILE_ID=$(echo $UPLOAD_RESPONSE | python3 -c "import sys, json; print(json.load(sys.stdin)['file_id'])")
echo "File ID: $FILE_ID"

# Step 2: Start analysis
echo -e "\nStep 2: Starting analysis..."
START_RESPONSE=$(curl -s -X POST "$BASE_URL/a2a/start" \
  -H "Content-Type: application/json" \
  -d "{\"pdf_ids\":[\"$FILE_ID\"],\"analysis_prompt\":\"Analysiere auf EU-Rechtskonformität\",\"flags\":{\"pdf\":true,\"audit\":\"full\"}}")

echo "Start response: $START_RESPONSE"

TASK_ID=$(echo $START_RESPONSE | python3 -c "import sys, json; print(json.load(sys.stdin)['task_id'])")
echo "Task ID: $TASK_ID"

# Step 3: Monitor SSE for 10 seconds
echo -e "\nStep 3: Monitoring SSE events for 10 seconds..."
timeout 10 curl -N "$BASE_URL/a2a/events/$TASK_ID" || true

echo -e "\n\n✅ Test 1 PASSED: Upload and start work correctly"
echo "Task ID for further testing: $TASK_ID"

