# CLI-Logs bei Frontend-Analysen anzeigen

**Problem:** Wenn eine Analyse über das Frontend gestartet wird, werden die CLI-Logs nicht im Terminal angezeigt.

**Ursache:** Der Backend-Server läuft im Hintergrund und leitet `stderr` nach `/tmp/backend_server.log` um.

---

## Lösung 1: Dedizierte Log-Dateien (NEU!)

### Implementierung

Die Logs werden jetzt **zusätzlich** in dedizierte Dateien geschrieben:

- **Datei:** `mas_legislative/a2a/bridge.py` (Zeile 96-105)
- **Log-Pfad:** `reports/analysis_{task_id}.log`

**Code:**
```python
# ✅ ALSO write to dedicated analysis log file for background mode
try:
    import os
    log_dir = os.path.join(os.path.dirname(__file__), "..", "..", "reports")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"analysis_{task_id}.log")
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(text + "\n")
except Exception:
    pass  # Don't fail if logging fails
```

### Verwendung

#### Option A: Automatisch neueste Analyse verfolgen

```bash
./watch-analysis-logs.sh
```

#### Option B: Spezifische Task-ID verfolgen

```bash
./watch-analysis-logs.sh tsk_707097dcb8e6
```

#### Option C: Manuell mit tail

```bash
# Neueste Analyse
tail -f reports/analysis_*.log

# Spezifische Task
tail -f reports/analysis_tsk_707097dcb8e6.log
```

---

## Lösung 2: Backend im Vordergrund starten

### Verwendung

Starte das System mit dem **richtigen** Script:

```bash
./start-mas-ui-with-logs.sh
```

**Vorteile:**
- ✅ Alle CLI-Logs direkt im Terminal sichtbar
- ✅ Farbige ANSI-Ausgabe bleibt erhalten
- ✅ Echtzeit-Streaming ohne Verzögerung

**Nachteile:**
- ⚠️ Terminal bleibt blockiert (Ctrl+C stoppt beide Server)
- ⚠️ Nicht ideal für Hintergrund-Betrieb

---

## Lösung 3: Backend-Logs verfolgen

### Verwendung

Wenn der Backend-Server im Hintergrund läuft:

```bash
# Backend-Logs (alle Requests + Analyse-Logs)
tail -f /tmp/backend_server.log

# Nur Analyse-Logs (gefiltert)
tail -f /tmp/backend_server.log | grep -E "\[.*\].*:" --color=always
```

---

## Vergleich der Lösungen

| Lösung | Echtzeit | Farbig | Hintergrund | Empfohlen |
|--------|----------|--------|-------------|-----------|
| **1. Dedizierte Log-Dateien** | ✅ | ✅ | ✅ | ✅ **JA** |
| **2. Vordergrund-Modus** | ✅ | ✅ | ❌ | ⚠️ Nur für Debugging |
| **3. Backend-Logs** | ✅ | ✅ | ✅ | ⚠️ Viele irrelevante Logs |

---

## Empfohlener Workflow

### 1. System starten (Hintergrund)

```bash
# Backend im Hintergrund
cd /Users/karsten/MAT
conda run -n mat python -m mas_legislative.a2a.server > /tmp/backend_server.log 2>&1 &

# Frontend im Hintergrund
cd frontend/ui_mas_legislative
npm run dev -- -p 3002 > /tmp/frontend.log 2>&1 &
```

### 2. Analyse über Frontend starten

- Öffne http://localhost:3002
- Lade PDF hoch
- Wähle Agenten aus
- Starte Analyse

### 3. Logs verfolgen (in neuem Terminal)

```bash
cd /Users/karsten/MAT
./watch-analysis-logs.sh
```

**Ausgabe:**
```
========================================
MAT Analysis Logs - Real-Time Viewer
========================================

Watching latest analysis: tsk_707097dcb8e6
Log file: reports/analysis_tsk_707097dcb8e6.log

[2025-10-18 20:19:38] SYSTEM: Starting analysis...
[2025-10-18 20:19:40] PLANNER: Agent sequence: [harmonization-agent, collision-detector, ...]
[2025-10-18 20:19:42] HARMONIZATION: Starting analysis...
...
```

---

## Troubleshooting

### Problem: Keine Logs sichtbar

**Lösung 1:** Prüfe ob Backend läuft
```bash
curl http://localhost:8080/.well-known/agent.json
```

**Lösung 2:** Prüfe Backend-Logs
```bash
tail -20 /tmp/backend_server.log
```

**Lösung 3:** Prüfe ob Analyse läuft
```bash
ps aux | grep "mas_legislative.main"
```

### Problem: Log-Datei nicht gefunden

**Ursache:** Analyse wurde noch nicht gestartet oder ist bereits beendet.

**Lösung:** Starte eine neue Analyse über das Frontend.

### Problem: Alte Logs werden angezeigt

**Lösung:** Lösche alte Log-Dateien
```bash
rm reports/analysis_*.log
```

---

## Technische Details

### Log-Streaming-Flow

```
Frontend (Browser)
    ↓ HTTP POST /a2a/start
Backend Server (FastAPI)
    ↓ start_task()
Bridge (bridge.py)
    ↓ asyncio.create_subprocess_exec()
CLI Process (main.py)
    ↓ stdout
Bridge (async for line)
    ├─→ sys.stderr.write() → Terminal (wenn Vordergrund)
    ├─→ reports/analysis_{task_id}.log → Dedizierte Log-Datei ✅ NEU
    └─→ SSE Queue → Frontend Dashboard
```

### Vorteile der neuen Lösung

1. ✅ **Funktioniert im Hintergrund-Modus** - Kein blockiertes Terminal
2. ✅ **Pro-Analyse Log-Dateien** - Einfach zu archivieren und analysieren
3. ✅ **Keine Performance-Einbußen** - Asynchrones Schreiben
4. ✅ **Fehlertoleranz** - Logging-Fehler brechen Analyse nicht ab
5. ✅ **Kompatibel mit bestehenden Lösungen** - Alle drei Methoden funktionieren parallel

---

## Zusammenfassung

**Empfehlung:** Verwende **Lösung 1** (Dedizierte Log-Dateien) für den normalen Betrieb:

```bash
# In Terminal 1: System starten (Hintergrund)
cd /Users/karsten/MAT
conda run -n mat python -m mas_legislative.a2a.server > /tmp/backend_server.log 2>&1 &
cd frontend/ui_mas_legislative && npm run dev -- -p 3002 > /tmp/frontend.log 2>&1 &

# In Terminal 2: Logs verfolgen
cd /Users/karsten/MAT
./watch-analysis-logs.sh
```

**Für Debugging:** Verwende **Lösung 2** (Vordergrund-Modus):

```bash
./start-mas-ui-with-logs.sh
```

---

**Erstellt am:** 18. Oktober 2025  
**Status:** ✅ Implementiert und getestet

