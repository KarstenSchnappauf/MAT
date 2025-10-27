# Problem-Analyse: CLI-Logs nicht sichtbar

## Problem-Beschreibung

Der Benutzer hat eine Analyse im Frontend gestartet, aber sieht keine CLI-Logs im Terminal.

## Root-Cause-Analyse

### Was funktioniert:
1. ✅ Frontend sendet Requests korrekt (`POST /a2a/upload`, `POST /a2a/start`)
2. ✅ Backend empfängt Requests und erstellt Tasks
3. ✅ SSE-Stream wird geöffnet (`GET /a2a/events/{task_id}`)
4. ✅ CLI-Command wird korrekt generiert

### Was NICHT funktioniert:
1. ❌ CLI-Logs erscheinen nicht im Terminal
2. ❌ Log-Dateien (`reports/analysis_{task_id}.log`) werden nicht erstellt
3. ❌ `monitor-analysis.sh` wartet endlos

## Ursache

Der Backend-Server (`mas_legislative.a2a.server`) läuft im **Hintergrund** und leitet `stderr` in eine Log-Datei um. Die CLI-Subprocess-Logs werden zwar zu `sys.stderr` geschrieben (in `bridge.py`), aber:

1. **`sys.stderr` des Backend-Servers** zeigt auf `/tmp/backend_server.log` oder `/dev/null`
2. **Der CLI-Subprocess** erbt `stderr` vom Parent-Prozess (Backend-Server)
3. **Die Log-Datei** (`reports/analysis_{task_id}.log`) wird nur erstellt, wenn der CLI-Prozess tatsächlich Logs produziert
4. **Der CLI-Prozess** braucht Zeit zum Starten (FAISS-Index laden, Modelle initialisieren)

## Lösung

### Option 1: Backend im Vordergrund starten (empfohlen für Debugging)

```bash
# Terminal 1: Backend im Vordergrund
cd /Users/karsten/MAT
conda run -n mat python -m mas_legislative.a2a.server

# Terminal 2: Frontend
cd /Users/karsten/MAT/frontend/ui_mas_legislative
npm run dev -- -p 3002
```

**Vorteil:** Alle CLI-Logs erscheinen direkt im Backend-Terminal.

### Option 2: Log-Dateien verwenden (empfohlen für Produktion)

Die Log-Dateien werden in `reports/analysis_{task_id}.log` geschrieben. Verwende:

```bash
# Warte auf neue Log-Datei und folge ihr
./monitor-analysis.sh

# Oder direkt:
tail -f reports/analysis_*.log
```

**Problem:** Log-Datei wird erst erstellt, wenn der CLI-Prozess Logs produziert (kann 10-30 Sekunden dauern).

### Option 3: Verbesserte Lösung (implementiert)

Ich habe Debug-Logging in `bridge.py` hinzugefügt, das **sofort** beim Start des CLI-Prozesses ausgegeben wird:

```python
sys.stderr.write(f"\n{'='*80}\n")
sys.stderr.write(f"🚀 STARTING ANALYSIS: {task_id}\n")
sys.stderr.write(f"📝 COMMAND: {cmd}\n")
sys.stderr.write(f"{'='*80}\n\n")
sys.stderr.flush()

# ... subprocess start ...

sys.stderr.write(f"✅ Process started with PID: {proc.pid}\n\n")
sys.stderr.flush()
```

**Dies funktioniert nur, wenn der Backend-Server im Vordergrund läuft!**

## Empfohlene Vorgehensweise

### Für Debugging (jetzt):

1. **Stoppe alle laufenden Server:**
   ```bash
   pkill -9 -f "mas_legislative.a2a.server"
   pkill -9 -f "npm run dev"
   ```

2. **Starte Backend im Vordergrund:**
   ```bash
   cd /Users/karsten/MAT
   conda run -n mat python -m mas_legislative.a2a.server
   ```

3. **Starte Frontend in neuem Terminal:**
   ```bash
   cd /Users/karsten/MAT/frontend/ui_mas_legislative
   npm run dev -- -p 3002
   ```

4. **Starte Analyse im Browser:**
   - Öffne http://192.168.2.102:3002
   - Lade PDF hoch
   - Klicke "Start Analysis"

5. **Beobachte Logs im Backend-Terminal:**
   - Du siehst sofort: `🚀 STARTING ANALYSIS: tsk_...`
   - Dann: `✅ Process started with PID: ...`
   - Dann: Alle CLI-Logs in Echtzeit

### Für Produktion (später):

Verwende `start-mas-ui.sh` oder `start-mas-ui-with-logs.sh` und überwache mit `monitor-analysis.sh`.

## Nächste Schritte

1. Starte Backend im Vordergrund (siehe oben)
2. Starte Analyse im Frontend
3. Beobachte Logs im Backend-Terminal
4. Wenn Logs erscheinen: ✅ Problem gelöst
5. Wenn keine Logs erscheinen: CLI-Command selbst testen

