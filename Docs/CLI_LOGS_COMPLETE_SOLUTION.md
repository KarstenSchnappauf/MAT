# ✅ VOLLSTÄNDIGE LÖSUNG: CLI-Logs sichtbar machen

## Problem

Du hast eine Analyse im Frontend gestartet, aber siehst keine CLI-Logs im Terminal.

## Ursache

Der Backend-Server läuft im **Hintergrund** und leitet `stderr` in eine Log-Datei um. Die CLI-Logs werden zwar geschrieben, aber nicht im Terminal angezeigt.

## Lösung: 3 Optionen

### 🚀 Option 1: Automatisches Start-Script (EMPFOHLEN)

Verwende das neue Script `start-with-visible-logs.sh`:

```bash
cd /Users/karsten/MAT
./start-with-visible-logs.sh
```

**Was passiert:**
1. ✅ Stoppt alle laufenden Server
2. ✅ Startet Frontend im Hintergrund (Port 3002)
3. ✅ Startet Backend im **Vordergrund** (Port 8080)
4. ✅ Alle CLI-Logs erscheinen direkt im Terminal
5. ✅ Ctrl+C stoppt beide Server

**Dann im Browser:**
- Öffne http://192.168.2.102:3002
- Lade PDF hoch
- Klicke "Start Analysis"
- **Logs erscheinen sofort im Terminal!**

---

### 📝 Option 2: Log-Dateien verwenden

Wenn der Backend-Server im Hintergrund läuft, werden Logs in Dateien geschrieben:

```bash
# Warte auf neue Analyse und folge den Logs
./monitor-analysis.sh

# Oder direkt:
tail -f reports/analysis_*.log

# Oder für spezifische Task-ID:
tail -f reports/analysis_tsk_abc123.log
```

**Hinweis:** Log-Dateien werden erst erstellt, wenn der CLI-Prozess tatsächlich Logs produziert (kann 10-30 Sekunden dauern).

---

### 🔧 Option 3: Manueller Start (für Debugging)

**Terminal 1 - Backend:**
```bash
cd /Users/karsten/MAT
conda run -n mat python -m mas_legislative.a2a.server
```

**Terminal 2 - Frontend:**
```bash
cd /Users/karsten/MAT/frontend/ui_mas_legislative
npm run dev -- -p 3002
```

**Browser:**
- http://192.168.2.102:3002

---

## Debug-Features

Ich habe Debug-Logging in `bridge.py` hinzugefügt, das **sofort** beim Start ausgegeben wird:

```
================================================================================
🚀 STARTING ANALYSIS: tsk_abc123
📝 COMMAND: conda run -n mat python -u -m mas_legislative.main /path/to/file.pdf ...
================================================================================

✅ Process started with PID: 12345

[Dann folgen alle CLI-Logs...]
```

---

## Troubleshooting

### Problem: Keine Logs erscheinen

**Prüfe, ob Backend läuft:**
```bash
curl http://localhost:8080/.well-known/agent.json
```

**Prüfe, ob CLI-Prozess läuft:**
```bash
ps aux | grep "mas_legislative.main" | grep -v grep
```

**Prüfe Backend-Logs:**
```bash
tail -f /tmp/backend_debug.log
```

### Problem: Frontend nicht erreichbar

**Prüfe, ob Frontend läuft:**
```bash
ps aux | grep "npm run dev" | grep -v grep
```

**Prüfe Frontend-Logs:**
```bash
tail -f /tmp/frontend.log
```

**Starte Frontend neu:**
```bash
cd /Users/karsten/MAT/frontend/ui_mas_legislative
npm run dev -- -p 3002
```

### Problem: "Port already in use"

**Stoppe alle Server:**
```bash
pkill -9 -f "mas_legislative.a2a.server"
pkill -9 -f "npm run dev"
```

**Dann starte neu mit:**
```bash
./start-with-visible-logs.sh
```

---

## Zusammenfassung

### ✅ Was jetzt funktioniert:

1. **Sofortige Debug-Ausgabe** beim Start des CLI-Prozesses
2. **Drei flexible Optionen** für Log-Anzeige
3. **Automatisches Start-Script** für einfaches Setup
4. **Log-Dateien** für Background-Betrieb
5. **Monitoring-Script** für Live-Verfolgung

### 🎯 Empfohlene Vorgehensweise:

1. Verwende `./start-with-visible-logs.sh` für Debugging
2. Verwende `./start-mas-ui.sh` + `./monitor-analysis.sh` für Produktion
3. Log-Dateien sind immer verfügbar in `reports/analysis_{task_id}.log`

---

## Nächste Schritte

1. **Starte System:**
   ```bash
   cd /Users/karsten/MAT
   ./start-with-visible-logs.sh
   ```

2. **Öffne Browser:**
   http://192.168.2.102:3002

3. **Starte Analyse:**
   - PDF hochladen
   - Agenten auswählen
   - "Start Analysis" klicken

4. **Beobachte Logs:**
   - Erscheinen sofort im Terminal
   - Mit ANSI-Farben
   - In Echtzeit

**Problem gelöst! 🎉**

