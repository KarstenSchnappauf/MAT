# MAS Legislative Frontend-Backend Integration

## Overview

This integration connects the Next.js UI (`frontend/ui_mas_legislative`) with the MAS Legislative backend (`mas_legislative`) via the A2A (Agent-to-Agent) protocol using FastAPI and Server-Sent Events (SSE).

## Architecture

### Backend (FastAPI A2A Server)
- **Base URL**: `http://localhost:8080` (configurable via `A2A_HOST`, `A2A_PORT`)
- **Transport**: HTTP REST + SSE
- **CORS**: Enabled for `http://localhost:3000` (configurable via `A2A_ALLOWED_ORIGINS`)

### Frontend (Next.js)
- **Base URL**: `http://localhost:3000`
- **Client**: TypeScript SDK in `lib/a2aClient.ts`
- **Real-time**: SSE hook in `lib/useTaskStream.ts`

## API Endpoints

### File Upload
```
POST /a2a/upload
Content-Type: multipart/form-data

Response: {
  file_id: string,
  name: string,
  size: number,
  type: string,
  server_path: string
}
```

### Start Analysis
```
POST /a2a/start
Content-Type: application/json

Body: {
  pdf_ids: string[],
  analysis_prompt?: string,
  flags?: { pdf?: boolean, audit?: string }
}

Response: {
  task_id: string,
  status: string,
  created_at: string
}
```

### Stream Events (SSE)
```
GET /a2a/events/{task_id}
Content-Type: text/event-stream

Events:
  - task_started: { type, data: { task_id }, ts }
  - agent_status: { type, data: { agent, id, status, progress }, ts }
  - kpi_update: { type, data: { conflicts, qualityIssues, score }, ts }
  - artifact: { type, data: { id, name, uri }, ts }
  - completed: { type, data: { success, kpis }, ts }
  - error: { type, data: { message }, ts }
  - heartbeat: { type, ts }
```

### Task Snapshot
```
GET /a2a/task/{task_id}

Response: {
  task_id: string,
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled",
  agents: AgentStatus[],
  kpis: { conflicts, qualityIssues, score },
  artifacts: string[]
}
```

### Conflicts
```
GET /a2a/task/{task_id}/conflicts?severity=&status=&category=&q=

Response: {
  conflicts: LegalConflict[],
  total: number
}
```

### Document
```
GET /a2a/task/{task_id}/document

Response: {
  lines: string[],
  sections: DocumentSection[],
  total_lines: number
}
```

### Annotations
```
GET /a2a/task/{task_id}/annotations

Response: {
  annotations: DocumentAnnotation[],
  total: number
}
```

### Feedback
```
POST /a2a/task/{task_id}/feedback
GET /a2a/task/{task_id}/feedback
```

### Memory
```
GET /a2a/memory/knowledge
GET /a2a/memory/training
POST /a2a/memory/optimize
GET /a2a/memory/export
POST /a2a/memory/import
```

### Cancel Task
```
POST /a2a/task/{task_id}/cancel

Response: {
  status: "cancelled",
  task_id: string
}
```

## Setup Instructions

### 1. Backend Setup

```bash
# Activate conda environment
conda activate mat

# Install FastAPI dependencies (if not already installed)
pip install fastapi uvicorn python-multipart

# Start the A2A server
cd /Users/karsten/MAT
python -m mas_legislative.a2a.server

# Server will start on http://localhost:8080
```

Environment variables (optional):
- `A2A_HOST`: Server host (default: `0.0.0.0`)
- `A2A_PORT`: Server port (default: `8080`)
- `A2A_ALLOWED_ORIGINS`: CORS origins (default: `http://localhost:3000,http://127.0.0.1:3000`)

### 2. Frontend Setup

```bash
# Navigate to frontend directory
cd /Users/karsten/MAT/frontend/ui_mas_legislative

# Install dependencies
npm install

# Create .env.local (optional - defaults already set)
echo "NEXT_PUBLIC_A2A_BASE_URL=http://localhost:8080" > .env.local

# Start development server
npm run dev

# Frontend will start on http://localhost:3000
```

## Usage Flow

1. **Upload Document**
   - Drag & drop or select PDF/TXT/DOC files
   - Files upload to backend immediately
   - Green "Ready" badge when uploaded

2. **Start Analysis**
   - Optionally enter analysis prompt
   - Click "Start Analysis" button
   - Task ID created, SSE stream starts

3. **Real-time Progress**
   - Dashboard shows 4 agent lanes with live status
   - KPI cards update (conflicts, quality issues, score)
   - Heartbeat every 15s keeps connection alive

4. **View Results**
   - Conflicts tab: filter by severity/status/category
   - Document viewer: annotated source with sections
   - Feedback: submit ratings and corrections
   - Memory: view learned patterns and training data

5. **Export**
   - Artifacts appear when analysis completes
   - Download Markdown or PDF report
   - Download audit logs and eval CSVs

## Component Mapping

### Frontend → Backend

| UI Component | Backend Endpoint | Data Flow |
|--------------|------------------|-----------|
| DocumentUpload | POST /a2a/upload | File → Server storage |
| DocumentUpload | POST /a2a/start | Start → Task ID |
| AnalysisDashboard | GET /a2a/events/{task_id} | SSE → Agent statuses |
| ConflictManagement | GET /a2a/task/{task_id}/conflicts | Filters → Conflicts[] |
| DocumentViewer | GET /a2a/task/{task_id}/document | → Lines[] + Sections[] |
| DocumentViewer | GET /a2a/task/{task_id}/annotations | → Annotations[] |
| FeedbackSystem | POST/GET /a2a/task/{task_id}/feedback | Feedback CRUD |
| MemoryManagement | GET /a2a/memory/* | Memory store |
| ArtifactViewer | GET /a2a/download/{task_id}/{artifact_id} | Download files |

## Real-Time Events (SSE)

The `useTaskStream` hook manages SSE connections with:
- **Automatic reconnection** with exponential backoff (max 5 attempts)
- **Heartbeat** every 15 seconds to keep connection alive
- **Structured events** mapped to UI state updates

Event handlers:
- `task_started` → connected = true, reset UI
- `agent_status` → update agent lane (running/completed)
- `kpi_update` → update conflict/quality/score cards
- `completed` → finalize scores, mark all running agents as completed
- `error` → show error message
- `heartbeat` → connection alive indicator

## Security & Performance

### Backend
- **File validation**: Type and size checks (max 50MB)
- **CORS**: Configurable allowed origins
- **Process isolation**: Each task runs in subprocess
- **Cleanup**: Cancel endpoint terminates subprocess

### Frontend
- **Error boundaries**: Graceful fallback to mocks
- **Loading states**: Skeleton screens and spinners
- **Debouncing**: Search filters debounced
- **Memory**: EventSource auto-cleanup on unmount

## Troubleshooting

### CORS Errors
If you see CORS errors in browser console:
```bash
# Set allowed origins on backend
export A2A_ALLOWED_ORIGINS="http://localhost:3000,http://127.0.0.1:3000"
python -m mas_legislative.a2a.server
```

### SSE Connection Fails
- Check backend is running on port 8080
- Check `NEXT_PUBLIC_A2A_BASE_URL` in frontend
- Check browser console for network errors
- Try Firefox/Chrome (Safari has SSE quirks)

### Upload Fails
- Check file size < 50MB
- Check file type (PDF, TXT, DOC, DOCX)
- Check backend logs for validation errors
- Check `/Users/karsten/MAT/uploads` directory exists

### No Conflicts/Annotations
- Analysis may still be running (check dashboard)
- Task may have failed (check error events)
- PDF may have no conflicts (check report artifact)

## Development Notes

### Adding New Endpoints
1. Add route to `mas_legislative/a2a/server.py`
2. Add bridge helper to `mas_legislative/a2a/bridge.py` if needed
3. Add method to `frontend/ui_mas_legislative/lib/a2aClient.ts`
4. Wire UI component to client method

### SSE Event Types
Add new event types in:
1. Backend: `mas_legislative/a2a/bridge.py` → `_parse_log_line_to_event`
2. Frontend: `frontend/ui_mas_legislative/lib/a2aClient.ts` → `SSEEvent` union type
3. Frontend: `frontend/ui_mas_legislative/lib/useTaskStream.ts` → event handler switch

### Testing
```bash
# Backend: Start server
python -m mas_legislative.a2a.server

# Frontend: Start dev server
cd frontend/ui_mas_legislative
npm run dev

# Upload test PDF via UI
# Monitor backend logs and browser console
```

## Production Considerations

### Backend
- [ ] Add authentication (Bearer token)
- [ ] Add rate limiting
- [ ] Add file cleanup cron
- [ ] Add persistent task storage (SQLite/Redis)
- [ ] Add multi-worker support (Gunicorn)
- [ ] Add HTTPS/TLS
- [ ] Add request logging

### Frontend
- [ ] Add auth token management
- [ ] Add request retry logic
- [ ] Add offline detection
- [ ] Add analytics tracking
- [ ] Build optimized production bundle
- [ ] Configure CDN for static assets

## References

- A2A Protocol: `mas_legislative/a2a/README.md`
- Agent Card: `GET /.well-known/agent.json`
- MAS CLI: `mas_legislative/README.md`
- Frontend Components: `frontend/ui_mas_legislative/components/`

