# Frontend-Backend Integration Tests

Umfassende End-to-End Tests für das MAT (MAS Legislative) System, die alle Frontend-Komponenten gegen ihre Backend-Endpunkte validieren.

## Übersicht

### Getestete Komponenten (7)

1. **DocumentUpload** - Datei-Upload & Analyse-Start
2. **AnalysisDashboard** - Live-Status & Agent-Überwachung
3. **ConflictManagement** - Konflikt-Anzeige & Filterung
4. **DocumentViewer** - Dokument-Anzeige mit Annotationen
5. **FeedbackSystem** - Feedback-Erstellung & -Anzeige
6. **MemoryManagement** - Wissensbasis & Training
7. **ArtifactViewer** - Report-Downloads

### Getestete Backend-Endpunkte (14)

- `/a2a/upload` (POST) - Datei-Upload
- `/a2a/start` (POST) - Analyse starten
- `/a2a/task/{task_id}` (GET) - Task-Status
- `/a2a/events/{task_id}` (GET/SSE) - Live-Events
- `/a2a/task/{task_id}/conflicts` (GET) - Konflikt-Liste
- `/a2a/task/{task_id}/document` (GET) - Dokument-Zeilen
- `/a2a/task/{task_id}/annotations` (GET) - Annotationen
- `/a2a/task/{task_id}/feedback` (POST/GET) - Feedback
- `/a2a/task/{task_id}/cancel` (POST) - Analyse abbrechen
- `/a2a/download/{task_id}/{artifact_id}` (GET) - Artefakt-Download
- `/a2a/memory/knowledge` (GET) - Wissensbasis
- `/a2a/memory/training` (GET) - Training-Daten
- `/a2a/memory/optimize` (POST) - Memory-Optimierung
- `/a2a/memory/export` (GET) - Memory-Export
- `/a2a` (POST/JSON-RPC) - artifacts.list

## Setup

### 1. Test-Dependencies installieren

```bash
cd /Users/karsten/MAT
conda activate mat
pip install -r testing/integration/requirements.txt
playwright install chromium
```

### 2. System starten

```bash
# Backend + Frontend starten
./start-mas-ui-with-logs.sh
```

Warte bis beide Services laufen:
- Backend: http://localhost:8080
- Frontend: http://localhost:3002

## Tests ausführen

### Alle Tests

```bash
cd /Users/karsten/MAT
./testing/integration/run_tests.sh
```

### Nur Backend-Tests

```bash
./testing/integration/run_tests.sh --backend-only
```

### Nur Frontend-Tests

```bash
./testing/integration/run_tests.sh --frontend-only
```

### Ohne langsame E2E-Tests

```bash
./testing/integration/run_tests.sh --no-e2e
```

### Mit Coverage-Report

```bash
./testing/integration/run_tests.sh --coverage
```

### Spezifische Tests

```bash
./testing/integration/run_tests.sh --filter "upload"
```

### Direkt mit Pytest

```bash
conda activate mat
pytest testing/integration/test_frontend_backend.py -v
```

## Test-Struktur

### Backend-Tests

Backend-Tests verwenden `FastAPI TestClient` für direkte API-Aufrufe:

```python
def test_document_upload_backend(backend_client, test_pdf_path):
    with open(test_pdf_path, "rb") as f:
        response = backend_client.post(
            "/a2a/upload",
            files={"file": ("test.pdf", f, "application/pdf")}
        )
    assert response.status_code == 200
```

### Frontend-Tests

Frontend-Tests verwenden `Playwright` für Browser-Automation:

```python
def test_document_upload_frontend(page, frontend_url, test_pdf_path):
    page.goto(frontend_url)
    page.locator('input[type="file"]').set_input_files(test_pdf_path)
    page.click('button:has-text("Start Analysis")')
```

### End-to-End Tests

E2E-Tests kombinieren beide:

```python
def test_e2e_workflow_structure(page, frontend_url):
    # 1. Upload
    # 2. Agent-Auswahl
    # 3. Analyse starten
    # 4. Dashboard überwachen
    # 5. Report downloaden
```

## Test-Kategorien

Tests sind mit Pytest-Markern kategorisiert:

- `@pytest.mark.backend` - Nur Backend
- `@pytest.mark.frontend` - Nur Frontend
- `@pytest.mark.e2e` - End-to-End
- `@pytest.mark.slow` - Langsame Tests (>10s)

## Reports

### HTML-Report

Nach Test-Durchlauf wird ein HTML-Report generiert:

```
reports/integration_test_report.html
```

Öffne im Browser für detaillierte Ergebnisse.

### Coverage-Report

Mit `--coverage` Flag wird ein Coverage-Report erstellt:

```
htmlcov/index.html
```

## Performance-Benchmarks

Die Tests validieren auch Performance-Kriterien:

- **Upload**: < 10 Sekunden
- **Task-Status**: < 1 Sekunde
- **Konflikt-Liste**: < 2 Sekunden

## Fehlerbehandlung

Tests validieren auch Error-Handling:

- Ungültige Task-IDs → 404
- Fehlende Dateien → 422
- Fehlende Felder → 400/422

## Troubleshooting

### Backend nicht erreichbar

```bash
# Prüfe ob Backend läuft
curl http://localhost:8080/.well-known/agent.json

# Starte Backend
conda activate mat
python -m mas_legislative.a2a.server
```

### Frontend nicht erreichbar

```bash
# Prüfe ob Frontend läuft
curl http://localhost:3002

# Starte Frontend
cd frontend/ui_mas_legislative
npm run dev -- -p 3002
```

### Playwright-Fehler

```bash
# Reinstall Playwright browsers
conda activate mat
playwright install chromium
```

### Test-PDF nicht gefunden

Stelle sicher, dass die Test-PDF existiert:

```bash
ls -la /Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf
```

## CI/CD Integration

Die Tests können in CI/CD-Pipelines integriert werden:

```yaml
# .github/workflows/integration-tests.yml
name: Integration Tests
on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Setup Conda
        uses: conda-incubator/setup-miniconda@v2
        with:
          environment-file: environment.yml
      - name: Start Services
        run: ./start-mas-ui-with-logs.sh &
      - name: Run Tests
        run: ./testing/integration/run_tests.sh --no-e2e
```

## Erfolgs-Kriterien

✅ **Alle Tests bestehen** (100% Pass-Rate)
✅ **Backend-Endpunkte** antworten korrekt
✅ **Frontend-Komponenten** funktionieren
✅ **SSE-Stream** liefert Live-Updates
✅ **Error-Handling** funktioniert
✅ **Performance** unter Limits

## Nächste Schritte

1. **Erweiterte E2E-Tests**: Vollständige Analyse-Workflows mit echten Agenten
2. **Load-Tests**: Mehrere parallele Analysen
3. **Stress-Tests**: Große PDFs (>100 Seiten)
4. **Security-Tests**: XSS, CSRF, Input-Validation
5. **Accessibility-Tests**: WCAG 2.1 Compliance

## Kontakt

Bei Fragen oder Problemen:
- Siehe Hauptdokumentation: `/Users/karsten/MAT/readme.md`
- Siehe A2A-Dokumentation: `/Users/karsten/MAT/mas_legislative/a2a/README.md`

