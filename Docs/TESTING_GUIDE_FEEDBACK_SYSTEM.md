# Testing Guide: Frontend Visualization & Feedback System

## Quick Start

### 1. Start the System

```bash
# Terminal 1: Start backend server
cd /Users/karsten/MAT
conda activate mat
python -m mas_legislative.a2a.server

# Terminal 2: Start frontend
cd /Users/karsten/MAT/frontend/ui_mas_legislative
npm run dev
```

### 2. Access the UI

Open browser: `http://localhost:3000`

## Test Scenarios

### Scenario 1: Basic Analysis with KPI Tracking

**Objective:** Verify real-time KPI updates during analysis

**Steps:**
1. Upload a test PDF (e.g., `Test_laws/test_law.pdf`)
2. Click "Start Analysis"
3. **Observe:**
   - Dashboard shows agent progress in real-time
   - KPI cards update with conflicts, quality issues, score
   - Score should reflect severity-weighted calculation

**Expected Results:**
- Conflicts count increases as analysis progresses
- Quality issues count updates independently
- Score decreases based on severity:
  - Critical: -20 points each
  - High: -15 points each
  - Medium: -10 points each
  - Low: -5 points each

### Scenario 2: Artifacts Verification

**Objective:** Confirm PDF input artifact is available

**Steps:**
1. After analysis completes, scroll to "Analysis Artifacts" section
2. **Verify presence of:**
   - ✅ "Original Input Document (PDF)" - the uploaded file
   - ✅ "Analysis Report (Markdown)" - if generated
   - ✅ "Analysis Report (PDF)" - if generated
   - ✅ "Audit Log (JSONL)" - if generated

**Expected Results:**
- All artifacts show "Ready" badge when available
- Download button works for each artifact
- PDF input artifact exists even before report generation completes

### Scenario 3: Conflict Management

**Objective:** Test conflict loading and filtering

**Steps:**
1. Click "Show Conflicts" button in dashboard
2. **Verify:**
   - Conflicts load from backend (not mock data)
   - Statistics cards show correct counts
   - Search box filters conflicts by title/description
   - Severity filter works (Critical, High, Medium, Low, All)
   - Status filter works (Unresolved, In Review, Resolved, Dismissed, All)
   - Category filter works

**Expected Results:**
- Real conflicts appear (check descriptions match findings)
- Filters update conflict list dynamically
- Expandable cards show full details with recommendations

### Scenario 4: Feedback Submission

**Objective:** Submit feedback and verify dual storage

**Steps:**
1. Navigate to "Feedback System" view
2. Click "New Feedback" button
3. **In the form:**
   - Select a conflict from dropdown (should show real conflicts, not hardcoded)
   - Choose feedback type (Validation, Correction, Suggestion, Rating)
   - For validation: select "Yes, this is correct" or "No, this is incorrect"
   - Set quality rating (1-5 stars)
   - Enter comment
   - If correction: add correction text
   - If suggestion: add suggestion text
4. Click "Submit Feedback"

**Expected Results:**
- Conflict dropdown populated with actual conflicts from analysis
- Form submits successfully
- New feedback appears in "Feedback History" section
- Statistics cards update immediately:
  - Total Feedback +1
  - Accuracy Rate recalculated
  - Avg Rating recalculated

**Backend Verification:**
```bash
# Check JSON storage
cat /Users/karsten/MAT/feedback/tsk_*.json

# Check Qdrant storage (via Python console)
from mas_legislative.tools.memory_store import get_memory
mem = get_memory()
results = mem.semantic.search("feedback", limit=10, mtype="feedback")
print(results)
```

### Scenario 5: Feedback Statistics

**Objective:** Verify real-time statistics calculation

**Steps:**
1. Submit multiple feedback entries with different ratings and correctness values
2. **Observe statistics cards:**
   - Total Feedback: Counts all entries
   - Accuracy Rate: % of feedback marked as "correct"
   - Avg Rating: Average of all ratings (1-5 scale)
   - Pending Reviews: Count of status="pending"
   - Implemented Suggestions: Count of status="implemented"

**Expected Results:**
- All statistics update automatically after each submission
- Accuracy rate = (correct count / total) * 100
- Avg rating = sum(ratings) / total
- Percentages rounded to 1 decimal place

### Scenario 6: Training Data Export

**Objective:** Export complete training dataset

**Steps:**
1. After submitting some feedback, click "Export Training Data" button
2. **Verify alert shows:**
   - Training file path: `feedback/training_{task_id}.json`
   - Findings count
   - Feedback count
3. Check file exists:
   ```bash
   cat /Users/karsten/MAT/feedback/training_tsk_*.json | jq .
   ```

**Expected Results:**
- Export creates JSON file with complete snapshot
- File contains:
  - `task_id`
  - `timestamp`
  - `document_lines` (array of PDF text lines)
  - `annotations` (array of annotations)
  - `findings` (array of analysis findings)
  - `feedback` (array of all feedback entries)

**Qdrant Verification:**
```python
from mas_legislative.tools.memory_store import get_memory
mem = get_memory()
results = mem.episodic.search("training", limit=10)
# Should show episodes with findings + feedback
```

### Scenario 7: Document Viewer with Annotations

**Objective:** View document with highlighted conflicts/issues

**Steps:**
1. Click "Document Viewer" button
2. **Verify:**
   - Document text loads from backend
   - Sections appear in left sidebar
   - Annotations highlight text in document
   - Click on highlighted text shows annotation details
3. **Toggle filters:**
   - Disable "Show Annotations" - highlights disappear
   - Disable "Show Conflicts" - only quality annotations show
   - Disable "Show Quality" - only conflict annotations show

**Expected Results:**
- Document renders with line numbers
- Annotations highlighted in appropriate colors:
  - Critical conflicts: Red
  - High conflicts: Orange
  - Medium/Low conflicts: Yellow
  - Quality issues: Blue
- Pagination works (if document > 50 lines)
- Search finds text and highlights matches

## API Endpoint Testing

### Backend Health Check

```bash
# Check server is running
curl http://localhost:8080/health || echo "Server not responding"

# List artifacts for a task
curl http://localhost:8080/a2a \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":"test","method":"artifacts.list","params":{"task_id":"tsk_xxx"}}'

# Get feedback stats
curl http://localhost:8080/a2a/task/tsk_xxx/feedback/stats

# Export training data
curl -X POST http://localhost:8080/a2a/task/tsk_xxx/export_training
```

## Debugging Tips

### Frontend Console

Open browser DevTools (F12) and check:
- **Network tab:** Verify API calls return 200 OK
- **Console tab:** Look for errors or warnings
- **React DevTools:** Inspect component state

### Backend Logs

```bash
# Watch server logs
tail -f /Users/karsten/MAT/reports/bridge_debug.log

# Watch analysis logs for specific task
tail -f /Users/karsten/MAT/reports/analysis_tsk_*.log
```

### Common Issues

**Issue:** Conflicts dropdown shows "No conflicts found"
- **Cause:** Analysis hasn't completed or no conflicts detected
- **Fix:** Wait for analysis to finish, check findings exist

**Issue:** KPIs show 0/0/0
- **Cause:** Findings not parsed from CLI output
- **Fix:** Check audit JSONL file exists and contains findings

**Issue:** Feedback submission fails
- **Cause:** Backend not running or Qdrant connection issue
- **Fix:** Check server logs, verify Qdrant is accessible

**Issue:** Training export fails
- **Cause:** No feedback or findings available
- **Fix:** Submit at least one feedback entry before exporting

## Performance Benchmarks

Expected performance on typical legal document (50-100 pages):

| Metric | Expected Value |
|--------|----------------|
| KPI update latency | < 100ms |
| Conflict loading | < 500ms |
| Feedback submission | < 300ms |
| Training data export | < 2s |
| Document rendering (50 lines/page) | < 200ms |

## Success Criteria

✅ All test scenarios pass
✅ No console errors in browser
✅ No exceptions in backend logs
✅ Feedback saved to both JSON and Qdrant
✅ Training data exports successfully
✅ Statistics calculate correctly in real-time
✅ UI responsive and smooth

## Next Steps After Testing

1. **Production Deployment:**
   - Set `A2A_HOST=0.0.0.0` and `A2A_PORT=8080` in production
   - Configure Qdrant connection for production instance
   - Set up backup for feedback JSON files

2. **Monitoring:**
   - Track feedback submission rate
   - Monitor Qdrant storage growth
   - Analyze accuracy rate trends

3. **User Training:**
   - Document feedback best practices
   - Train legal experts on using system
   - Establish review workflow

4. **Data Analysis:**
   - Export training data regularly
   - Analyze common correction patterns
   - Identify areas for agent improvement

