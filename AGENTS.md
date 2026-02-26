# AGENTS.md

## Cursor Cloud specific instructions

### Project Overview

MAT (Multi-Agent Legislative Analysis System) is a master's thesis project with a Python backend (FastAPI/LangGraph) and a Next.js 15 frontend. It uses Qdrant as a vector database for German/EU law retrieval.

### Architecture

| Service | Port | Tech |
|---------|------|------|
| Backend API | 8765 | FastAPI + Uvicorn (Python 3.11) |
| Frontend | 3000 | Next.js 15.2 + Turbopack |
| Qdrant | 6333 | Docker container |

### Running Services

1. **Qdrant**: `sudo docker start qdrant` (container is already created; if missing: `sudo docker run -d --name qdrant -p 6333:6333 qdrant/qdrant`)
2. **Backend**: `source /workspace/.venv/bin/activate && cd /workspace && python -m uvicorn mas_legislative.a2a.server:app --host 0.0.0.0 --port 8765`
3. **Frontend**: `cd /workspace/frontend/ui_mas_legislative && npm run dev`

The frontend connects to the backend via `NEXT_PUBLIC_A2A_PORT=8765` (configured in `frontend/ui_mas_legislative/.env.local`).

### Key Gotchas

- **OPENAI_API_KEY required**: The backend's `config.py` raises `ValueError` on import if `OPENAI_API_KEY` is not set. A placeholder `.env` file exists at `/workspace/.env`; set a real key for actual analysis functionality.
- **Python venv**: The project uses a venv at `/workspace/.venv` with Python 3.11 (installed via deadsnakes PPA). Always activate it before running backend commands.
- **faiss-cpu**: Installed via pip (works on Linux); the README recommends conda only for macOS OpenMP safety.
- **`next build` type error**: There is a pre-existing TypeScript strict-mode error in `app/page.tsx` (line 53, `string | null` assignability). `next dev --turbopack` works fine despite this.
- **Docker nested containers**: This VM runs inside a container. Docker uses `fuse-overlayfs` storage driver and `iptables-legacy`. Start dockerd with `sudo dockerd &>/tmp/dockerd.log &` if it's not running.
- **python-multipart**: Required by FastAPI for file uploads but not listed in `requirements_mat.txt`. It's installed in the venv already.

### Lint & Test Commands

- **Frontend lint**: `cd frontend/ui_mas_legislative && npx next lint`
- **Backend lint**: `source /workspace/.venv/bin/activate && flake8 mas_legislative/ --max-line-length=120`
- **Backend tests**: `source /workspace/.venv/bin/activate && pytest testing/integration/test_frontend_backend.py -k "not playwright and not browser and not page"`
- **Full test details**: See `readme.md` (Contributing > Testing section) and `testing/integration/README.md`
