# MAS Legislative UI - Deployment Guide

## Development Deployment (Localhost)

### Prerequisites
- Conda environment `mat` with all dependencies
- Node.js 18+ and npm
- Python 3.10+
- Qdrant running on localhost:6333
- OpenAI API key configured in `.env`

### Quick Start
```bash
cd /Users/karsten/MAT
./start-mas-ui.sh
```

This starts:
- Backend on `http://localhost:8080`
- Frontend on `http://localhost:3000`

### Manual Start

**Terminal 1 - Backend:**
```bash
cd /Users/karsten/MAT
conda activate mat

# Ensure dependencies
pip install fastapi uvicorn python-multipart

# Start A2A server
python -m mas_legislative.a2a.server

# Check health
curl http://localhost:8080/.well-known/agent.json
```

**Terminal 2 - Frontend:**
```bash
cd /Users/karsten/MAT/frontend/ui_mas_legislative

# First time: install
npm install

# Start dev server
npm run dev

# Open http://localhost:3000
```

## Environment Configuration

### Backend (`mas_legislative/.env`)
```bash
# OpenAI (required)
OPENAI_API_KEY=sk-proj-...

# Qdrant (required)
QDRANT_HOST=localhost
QDRANT_PORT=6333

# A2A Server (optional - defaults shown)
A2A_HOST=0.0.0.0
A2A_PORT=8080
A2A_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Conda/Python (optional - for bridge)
MAT_CONDA_ENV=mat
# MAT_PYTHON=/path/to/conda/envs/mat/bin/python
```

### Frontend (`frontend/ui_mas_legislative/.env.local`)
```bash
# A2A Backend URL
NEXT_PUBLIC_A2A_BASE_URL=http://localhost:8080
```

## Production Deployment

### Option A: Docker Compose

Create `docker-compose.yml`:
```yaml
version: '3.8'

services:
  qdrant:
    image: qdrant/qdrant:latest
    ports:
      - "6333:6333"
    volumes:
      - ./qdrant_storage:/qdrant/storage

  backend:
    build:
      context: .
      dockerfile: Dockerfile.backend
    ports:
      - "8080:8080"
    environment:
      - OPENAI_API_KEY=${OPENAI_API_KEY}
      - QDRANT_HOST=qdrant
      - QDRANT_PORT=6333
      - A2A_HOST=0.0.0.0
      - A2A_PORT=8080
    depends_on:
      - qdrant
    volumes:
      - ./uploads:/app/uploads
      - ./reports:/app/reports

  frontend:
    build:
      context: ./frontend/ui_mas_legislative
      dockerfile: Dockerfile
    ports:
      - "3000:3000"
    environment:
      - NEXT_PUBLIC_A2A_BASE_URL=http://backend:8080
    depends_on:
      - backend
```

**Dockerfile.backend:**
```dockerfile
FROM continuumio/miniconda3

WORKDIR /app

# Copy conda environment
COPY mas_legislative/requirements_mat.txt .
RUN conda create -n mat python=3.10 -y && \
    conda run -n mat pip install -r requirements_mat.txt

# Copy application
COPY mas_legislative /app/mas_legislative
COPY uploads /app/uploads
COPY reports /app/reports

EXPOSE 8080

CMD ["conda", "run", "-n", "mat", "python", "-m", "mas_legislative.a2a.server"]
```

**Frontend Dockerfile:**
```dockerfile
FROM node:18-alpine

WORKDIR /app

COPY package*.json ./
RUN npm ci --only=production

COPY . .
RUN npm run build

EXPOSE 3000

CMD ["npm", "start"]
```

### Option B: Systemd Services

**Backend service** (`/etc/systemd/system/mas-backend.service`):
```ini
[Unit]
Description=MAS Legislative A2A Backend
After=network.target

[Service]
Type=simple
User=karsten
WorkingDirectory=/Users/karsten/MAT
Environment="PATH=/Users/karsten/miniconda3/envs/mat/bin:/usr/bin"
ExecStart=/Users/karsten/miniconda3/envs/mat/bin/python -m mas_legislative.a2a.server
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

**Frontend service** (`/etc/systemd/system/mas-frontend.service`):
```ini
[Unit]
Description=MAS Legislative Frontend
After=network.target mas-backend.service

[Service]
Type=simple
User=karsten
WorkingDirectory=/Users/karsten/MAT/frontend/ui_mas_legislative
ExecStart=/usr/bin/npm start
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable mas-backend mas-frontend
sudo systemctl start mas-backend mas-frontend
sudo systemctl status mas-backend mas-frontend
```

### Option C: PM2 (Process Manager)

```bash
# Install PM2
npm install -g pm2

# Create ecosystem config
cat > ecosystem.config.js << EOF
module.exports = {
  apps: [
    {
      name: 'mas-backend',
      cwd: '/Users/karsten/MAT',
      script: 'conda',
      args: 'run -n mat python -m mas_legislative.a2a.server',
      interpreter: '/bin/bash',
      env: {
        A2A_HOST: '0.0.0.0',
        A2A_PORT: 8080
      }
    },
    {
      name: 'mas-frontend',
      cwd: '/Users/karsten/MAT/frontend/ui_mas_legislative',
      script: 'npm',
      args: 'start',
      env: {
        NEXT_PUBLIC_A2A_BASE_URL: 'http://localhost:8080'
      }
    }
  ]
}
EOF

# Start
pm2 start ecosystem.config.js

# Monitor
pm2 logs
pm2 status

# Restart
pm2 restart all

# Stop
pm2 stop all
```

## Reverse Proxy (Nginx)

For production with HTTPS:

```nginx
server {
    listen 443 ssl http2;
    server_name mas-legislative.example.com;

    ssl_certificate /etc/letsencrypt/live/example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/example.com/privkey.pem;

    # Frontend
    location / {
        proxy_pass http://localhost:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_cache_bypass $http_upgrade;
    }

    # Backend API
    location /a2a {
        proxy_pass http://localhost:8080;
        proxy_http_version 1.1;
        
        # SSE specific
        proxy_set_header Connection '';
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding off;
        
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        
        # Timeouts for long-running analysis
        proxy_read_timeout 600s;
        proxy_connect_timeout 600s;
    }

    # Agent card
    location /.well-known {
        proxy_pass http://localhost:8080;
    }
}
```

Update frontend `.env.local`:
```bash
NEXT_PUBLIC_A2A_BASE_URL=https://mas-legislative.example.com
```

Update backend CORS:
```bash
A2A_ALLOWED_ORIGINS=https://mas-legislative.example.com
```

## Monitoring & Logging

### Backend Logs
```bash
# View A2A server logs
tail -f /Users/karsten/MAT/mas_legislative/a2a/server.log

# View analysis logs (per task)
tail -f /Users/karsten/MAT/reports/audit_*.jsonl

# Monitor uploads
ls -lh /Users/karsten/MAT/uploads/
```

### Frontend Logs
```bash
# Dev mode: Terminal output
npm run dev

# Production: PM2 logs
pm2 logs mas-frontend
```

### Health Checks
```bash
# Backend health
curl http://localhost:8080/.well-known/agent.json

# Frontend health
curl http://localhost:3000

# End-to-end test
curl -F "file=@test.pdf" http://localhost:8080/a2a/upload
```

## Backup & Recovery

### Data Directories
- `uploads/` - Uploaded PDFs (transient, can be cleaned)
- `reports/` - Generated reports (important, backup regularly)
- `feedback/` - User feedback (important, backup regularly)
- Qdrant storage - Vector collections (critical, backup via Qdrant snapshot)

### Backup Script
```bash
#!/bin/bash
BACKUP_DIR="/backups/mas_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$BACKUP_DIR"

# Reports and feedback
cp -r /Users/karsten/MAT/reports "$BACKUP_DIR/"
cp -r /Users/karsten/MAT/feedback "$BACKUP_DIR/"

# Qdrant snapshot
curl -X POST http://localhost:6333/collections/bundesgesetze/snapshots
curl -X POST http://localhost:6333/collections/eu_law/snapshots

tar -czf "$BACKUP_DIR.tar.gz" "$BACKUP_DIR"
echo "Backup saved: $BACKUP_DIR.tar.gz"
```

## Troubleshooting

### Backend won't start
```bash
# Check conda env
conda activate mat
python -c "import fastapi; print('OK')"

# Check port not in use
lsof -i :8080

# Run with debug
uvicorn mas_legislative.a2a.server:app --reload --log-level debug
```

### Frontend won't start
```bash
# Clear Next.js cache
rm -rf .next
npm install
npm run dev

# Check port
lsof -i :3000
```

### CORS errors
```bash
# Check allowed origins
echo $A2A_ALLOWED_ORIGINS

# Update and restart
export A2A_ALLOWED_ORIGINS="http://localhost:3000"
python -m mas_legislative.a2a.server
```

### SSE disconnects frequently
- Check firewall settings
- Check proxy buffering (if using nginx)
- Increase heartbeat interval in `bridge.py` if needed
- Check network stability

### Upload fails
```bash
# Check upload directory
ls -ld /Users/karsten/MAT/uploads

# Check permissions
chmod 755 /Users/karsten/MAT/uploads

# Check disk space
df -h
```

## Maintenance

### Cleanup Old Files
```bash
# Remove uploads older than 7 days
find /Users/karsten/MAT/uploads -type f -mtime +7 -delete

# Remove old reports (keep last 30 days)
find /Users/karsten/MAT/reports -type f -name "*.md" -mtime +30 -delete
```

### Update Dependencies
```bash
# Backend
conda activate mat
pip install --upgrade -r mas_legislative/requirements_mat.txt

# Frontend
cd frontend/ui_mas_legislative
npm update
npm audit fix
```

## Support

- Integration docs: `INTEGRATION_README.md`
- Testing guide: `INTEGRATION_TESTING.md`
- Quick start: `QUICK_START_UI.md`
- This summary: `INTEGRATION_SUMMARY.md`
- A2A protocol: `mas_legislative/a2a/README.md`

