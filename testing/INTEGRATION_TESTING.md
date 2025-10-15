# MAS Legislative UI Integration Testing Guide

## Quick Start Test

### 1. Start Both Servers

```bash
# Option A: Use the startup script
cd /Users/karsten/MAT
./start-mas-ui.sh

# Option B: Start manually
# Terminal 1 - Backend
conda activate mat
python -m mas_legislative.a2a.server

# Terminal 2 - Frontend
cd frontend/ui_mas_legislative
npm run dev
```

### 2. Verify Services

Backend health check:
```bash
curl http://localhost:8080/.well-known/agent.json
# Should return agent card JSON
```

Frontend: Open `http://localhost:3000` in browser

## Test Scenarios

### Test 1: File Upload + Analysis Start

**Steps:**
1. Open `http://localhost:3000`
2. Drag & drop a test PDF (e.g., `Test_laws/nis2-regierungsentwurf_2025.pdf`)
3. Wait for green "Ready" badge
4. Optionally enter prompt: "Analysiere auf EU-Rechtskonformität"
5. Click "Start Analysis"

**Expected:**
- Upload progress shows 0-100%
- "Ready" badge appears
- Toast: "Upload erfolgreich"
- After clicking Start: Toast "Analyse gestartet"
- Dashboard shows "Running" badge
- Agent lanes start showing progress

**Check Backend Logs:**
```bash
# Should see:
# - Upload request
# - Task created: tsk_xxxxx
# - CLI command spawned
# - Agent logs streaming
```

### Test 2: Real-Time Agent Progress (SSE)

**Steps:**
1. Complete Test 1
2. Watch the Analysis Dashboard

**Expected:**
- "Conflict Detector" lane: idle → running (25%) → completed (100%)
- "Quality Analyzer" lane: idle → running → completed
- "Semantic Processor" lane: idle → running → completed
- "Compliance Checker" lane: idle → running → completed
- Overall progress bar increases
- KPI cards update with live counts

**Check Browser DevTools:**
- Network tab → EventStream active
- Console → SSE events logged
- No CORS errors

### Test 3: View Conflicts

**Steps:**
1. Complete Test 2 (wait for analysis to finish)
2. Click "Show Conflicts" button
3. Apply filters (severity: "high", status: "unresolved")
4. Search for "penalty"
5. Click on a conflict to expand details

**Expected:**
- Conflicts load from backend
- Filter/search updates list immediately
- Expanded conflict shows:
  - Location (sections)
  - Conflicting elements
  - Recommendation
  - Detection timestamp
  - Confidence %

**Check Network:**
```
GET /a2a/task/{task_id}/conflicts?severity=high&status=unresolved&q=penalty
Response: { conflicts: [...], total: N }
```

### Test 4: Document Viewer

**Steps:**
1. Click "Document Viewer" button
2. Browse sections in left sidebar
3. Click on a section
4. Toggle "Annotations" on/off
5. Search for "article"

**Expected:**
- Document lines load with line numbers
- Sections list populated
- Clicking section scrolls to line
- Annotations highlighted on matching lines
- Search highlights matching text
- Zoom slider works

### Test 5: Submit Feedback

**Steps:**
1. Go to "Feedback System"
2. Click "New Feedback"
3. Select a conflict
4. Choose feedback type: "Validation"
5. Select "Yes, this is correct"
6. Rate 5 stars
7. Enter comment: "Correctly identified"
8. Click "Submit Feedback"

**Expected:**
- Form validates required fields
- POST request to `/a2a/task/{task_id}/feedback`
- Feedback appears in history list
- Status: "pending"
- Toast: Success message

### Test 6: Memory Management

**Steps:**
1. Go to "Memory Management"
2. View knowledge entries
3. Click "Optimize"
4. Click "Export"
5. Save JSON file
6. Click "Import" and select saved file

**Expected:**
- Knowledge base loads from semantic memory
- Training data loads from episodic memory
- Optimize returns success
- Export downloads JSON
- Import accepts and processes JSON

### Test 7: Download Artifacts

**Steps:**
1. Complete Test 2 (analysis finished)
2. Scroll to "Analysis Artifacts" card
3. Click "Download" on "Analysis Report (Markdown)"
4. Click "Download" on "Analysis Report (PDF)"

**Expected:**
- Artifacts list shows available files
- "Ready" badge on completed artifacts
- Download opens file in new tab
- Files contain analysis results

### Test 8: Error Handling

**Steps:**
1. Upload an invalid file type (e.g., .exe)
2. Try to start analysis with no files
3. Disconnect network, wait for reconnect

**Expected:**
- Invalid file type: Error toast
- No files: Button disabled
- Network disconnect: SSE reconnects with exponential backoff (1s, 2s, 4s, 8s, 16s)

### Test 9: Concurrent Tasks

**Steps:**
1. Upload PDF #1, start analysis → Task A
2. Upload PDF #2, start analysis → Task B
3. Switch between conflict views

**Expected:**
- Each task has unique ID
- Switching loads correct conflicts
- No cross-contamination
- Both can run concurrently

### Test 10: Cancel Task

**Steps:**
1. Start a long-running analysis
2. Watch agents start running
3. Create cancel button in UI (future)
4. Click cancel

**Expected:**
- POST `/a2a/task/{task_id}/cancel`
- Process terminated
- Status → "cancelled"
- Dashboard shows stopped state

## Performance Benchmarks

### Upload
- 1MB PDF: < 1 second
- 10MB PDF: < 5 seconds
- 50MB PDF: < 30 seconds (max allowed)

### Analysis (NIS2 example)
- Preprocessing: 10-20s
- Agent execution: 2-5 minutes
- Total: 3-6 minutes
- SSE events: ~50-200 during run

### Data Retrieval
- GET conflicts: < 500ms
- GET document: < 1s (depends on PDF size)
- GET annotations: < 300ms
- GET artifacts list: < 100ms

## Integration Checklist

- [x] Backend: Upload endpoint
- [x] Backend: Start endpoint
- [x] Backend: SSE structured events
- [x] Backend: Task snapshot
- [x] Backend: Conflicts endpoint
- [x] Backend: Document endpoint
- [x] Backend: Annotations endpoint
- [x] Backend: Feedback CRUD
- [x] Backend: Memory endpoints
- [x] Backend: Cancel endpoint
- [x] Backend: CORS enabled
- [x] Frontend: API client SDK
- [x] Frontend: SSE hook
- [x] Frontend: Upload component
- [x] Frontend: Dashboard SSE
- [x] Frontend: Conflicts loading
- [x] Frontend: Document viewer
- [x] Frontend: Feedback system
- [x] Frontend: Memory management
- [x] Frontend: Artifact viewer
- [x] Frontend: Toast notifications
- [ ] End-to-end test suite
- [ ] Load testing
- [ ] Security audit
- [ ] Production deployment

## Known Limitations

1. **Single PDF per task**: CLI supports one PDF; multi-file needs CLI extension
2. **No pause/resume**: Cancel only; resume would need state persistence
3. **In-memory task storage**: Tasks lost on server restart; use Redis for production
4. **Annotation line mapping**: Heuristic; PDF page→line mapping needs improvement
5. **Agent progress granularity**: Derived from log parsing; consider explicit progress API

## Next Steps

1. **Enhance SSE events**: Emit KPI updates during run (not just at end)
2. **Progress API**: Add `/a2a/task/{task_id}/progress` for polling fallback
3. **Batch operations**: Multi-file analysis, bulk feedback
4. **Comparison mode**: Side-by-side PDF comparison
5. **Export formats**: DOCX, HTML, JSON report formats
6. **Collaboration**: Multi-user feedback, conflict resolution voting

