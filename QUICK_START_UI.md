# MAS Legislative UI - Quick Start

## 1-Minute Setup

```bash
# Terminal 1 - Start Backend
cd /Users/karsten/MAT
conda activate mat
python -m mas_legislative.a2a.server

# Terminal 2 - Start Frontend  
cd /Users/karsten/MAT/frontend/ui_mas_legislative
npm install  # First time only
npm run dev

# Open browser: http://localhost:3000
```

## Or Use Startup Script

```bash
cd /Users/karsten/MAT
./start-mas-ui.sh
# Starts both servers automatically
```

## First Analysis

1. **Upload**: Drag PDF to upload area
2. **Prompt** (optional): "Prüfe EU-Rechtskonformität"
3. **Start**: Click "Start Analysis"
4. **Watch**: Live agent progress
5. **Results**: View conflicts, download report

## URLs

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8080 |
| Agent Card | http://localhost:8080/.well-known/agent.json |
| Reports | http://localhost:8080/reports |

## Features

### Dashboard
- Real-time agent status (4 lanes)
- Live KPI updates (conflicts, issues, score)
- SSE stream with auto-reconnect

### Conflicts
- Filter by severity/status/category
- Search by keyword
- Expandable detail cards
- Submit feedback on conflicts

### Document Viewer
- Annotated source view
- Section navigation
- Zoom controls
- Click annotations for details

### Artifacts
- Download Markdown report
- Download PDF report
- Download audit logs
- Download evaluation CSVs

### Feedback & Memory
- Rate conflict detection quality
- Submit corrections/suggestions
- View learned patterns
- Export/import knowledge base

## Environment Variables

### Backend (.env)
```bash
A2A_HOST=0.0.0.0
A2A_PORT=8080
A2A_ALLOWED_ORIGINS=http://localhost:3000
```

### Frontend (.env.local)
```bash
NEXT_PUBLIC_A2A_BASE_URL=http://localhost:8080
```

## Troubleshooting

### "Connection refused"
→ Backend not running. Start with `python -m mas_legislative.a2a.server`

### CORS errors
→ Check `A2A_ALLOWED_ORIGINS` includes frontend URL

### Upload fails
→ Check file size < 50MB, type is PDF/TXT/DOC/DOCX

### No conflicts shown
→ Wait for analysis to complete (check artifacts)

### SSE disconnects
→ Auto-reconnect after 1s (exponential backoff)

## Testing

Use test PDFs from `Test_laws/`:
- `nis2-regierungsentwurf_2025.pdf` (NIS2 analysis)
- `20250822-entwurf-...pdf` (Straftatbestände)

## Architecture

```
Browser (React)
  ↓ HTTP POST
A2A Server (FastAPI) ← /a2a/upload, /a2a/start
  ↓ subprocess
MAS CLI (Python) ← main.py --pdf --prompt
  ↓ stdout
A2A Bridge ← parse logs
  ↓ SSE
Browser ← real-time events
```

## Support

- Full docs: `INTEGRATION_README.md`
- Testing: `INTEGRATION_TESTING.md`
- A2A Protocol: `mas_legislative/a2a/README.md`
- MAS Docs: `mas_legislative/README.md`

