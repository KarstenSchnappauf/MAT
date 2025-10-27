# 📊 MAS Legislative Analysis Monitoring

## Übersicht

Dieses Dokument beschreibt, wie Sie laufende Analysen im MAS Legislative System überwachen können.

---

## 🚀 Quick Start

### Automatisches Monitoring (empfohlen)

```bash
./monitor-analysis.sh
```

Das Script:
- ✅ Wartet auf neue Analyse-Starts
- ✅ Erkennt automatisch laufende Analysen
- ✅ Zeigt Live-Logs mit Farben
- ✅ Listet letzte 5 Analysen auf

### Spezifische Task überwachen

```bash
./monitor-analysis.sh tsk_abc123
```

### Neueste Analyse direkt folgen

```bash
tail -f $(ls -t reports/analysis_*.log | head -1)
```

---

## 📋 Log-Dateien

### Speicherort

Alle Analyse-Logs werden gespeichert in:
```
/Users/karsten/MAT/reports/analysis_<task_id>.log
```

### Format

Jede Log-Datei enthält:
- ✅ Vollständige CLI-Ausgabe mit ANSI-Farben
- ✅ Alle Agent-Logs und Reasoning-Traces
- ✅ Progress-Updates und KPIs
- ✅ Fehler und Warnungen
- ✅ Finale Ergebnisse

### Beispiel

```
reports/
├── analysis_tsk_707097dcb8e6.log
├── analysis_tsk_fc95c6598b3b.log
└── analysis_tsk_ec1012616f3a.log
```

---

## 🔍 Nützliche Befehle

### Alle Log-Dateien auflisten

```bash
ls -lht reports/analysis_*.log
```

### Letzte 50 Zeilen der neuesten Analyse

```bash
tail -50 $(ls -t reports/analysis_*.log | head -1)
```

### Nach Fehler suchen

```bash
grep -i "error\|failed\|exception" reports/analysis_*.log
```

### Nach spezifischem Agent suchen

```bash
grep "COLLISION_DETECTOR\|CONSTITUTION_EU_VERIFIER" reports/analysis_tsk_*.log
```

### Analyse-Dauer ermitteln

```bash
head -1 reports/analysis_tsk_*.log  # Start-Zeit
tail -1 reports/analysis_tsk_*.log  # End-Zeit
```

---

## 🎯 Monitoring-Workflow

### 1. Monitoring starten

```bash
cd /Users/karsten/MAT
./monitor-analysis.sh
```

**Ausgabe:**
```
╔══════════════════════════════════════════════════════════════╗
║     📊 MAS Legislative Analysis Monitor                     ║
╚══════════════════════════════════════════════════════════════╝

⏳ Waiting for analysis to start...
Monitoring: /Users/karsten/MAT/reports

Recent analyses:
  • -rw-r--r--  1 karsten  staff  12345 Oct 18 20:53 analysis_tsk_abc123.log
```

### 2. Analyse im Frontend starten

1. Browser öffnen: `http://192.168.2.102:3002`
2. PDF hochladen
3. Agenten auswählen
4. "Start Analysis" klicken

### 3. Live-Logs beobachten

Das Monitoring-Script erkennt automatisch den Start und zeigt:

```
✅ New analysis detected!
Task ID: tsk_707097dcb8e6
Log file: analysis_tsk_707097dcb8e6.log

════════════════════════════════════════════════════════════════
                    📋 LIVE LOGS START HERE                     
════════════════════════════════════════════════════════════════

[2025-10-18 20:53:45] [SYSTEM] Starting MAS Legislative Analysis
[2025-10-18 20:53:46] [PLANNER] Planning agent sequence...
[2025-10-18 20:53:48] [COLLISION_DETECTOR] Starting collision detection...
...
```

### 4. Analyse abgeschlossen

Das Monitoring läuft bis zum Ende der Analyse und zeigt:
- ✅ Alle Agent-Ergebnisse
- ✅ Finale KPIs
- ✅ Report-Generierung
- ✅ Speicherort des Reports

---

## 🛠️ Erweiterte Funktionen

### Mehrere Terminals

**Terminal 1:** Backend-Server
```bash
conda run -n mat python -m mas_legislative.a2a.server
```

**Terminal 2:** Frontend
```bash
cd frontend/ui_mas_legislative
npm run dev -- -p 3002
```

**Terminal 3:** Monitoring
```bash
./monitor-analysis.sh
```

### Log-Analyse nach Abschluss

```bash
# Alle Agenten anzeigen
grep "\[.*AGENT\]" reports/analysis_tsk_*.log

# Nur Fehler
grep -i "error\|failed" reports/analysis_tsk_*.log

# Performance-Metriken
grep "Performance\|Duration\|Time:" reports/analysis_tsk_*.log

# Findings zählen
grep -c "Finding:" reports/analysis_tsk_*.log
```

### Log-Dateien bereinigen

```bash
# Alte Logs löschen (älter als 7 Tage)
find reports/analysis_*.log -mtime +7 -delete

# Alle Logs löschen
rm reports/analysis_*.log
```

---

## 🔧 Troubleshooting

### Problem: Keine Logs erscheinen

**Lösung 1:** Prüfen, ob Backend läuft
```bash
ps aux | grep mas_legislative.a2a.server
```

**Lösung 2:** Prüfen, ob Log-Verzeichnis existiert
```bash
mkdir -p /Users/karsten/MAT/reports
```

**Lösung 3:** Backend-Logs prüfen
```bash
tail -f /tmp/backend_server.log
```

### Problem: Monitoring erkennt Analyse nicht

**Lösung:** Log-Datei manuell finden und folgen
```bash
ls -lt reports/analysis_*.log | head -1
tail -f reports/analysis_<task_id>.log
```

### Problem: Logs sind leer

**Lösung:** Bridge-Konfiguration prüfen
```bash
grep "sys.stderr.write" mas_legislative/a2a/bridge.py
```

Die Zeile sollte existieren:
```python
sys.stderr.write(text + "\n")
sys.stderr.flush()
```

---

## 📊 Log-Format

### Agent-Logs

```
[TIMESTAMP] [AGENT_NAME] Status: Message
```

Beispiel:
```
[2025-10-18 20:53:48] [COLLISION_DETECTOR] Starting collision detection...
[2025-10-18 20:53:50] [COLLISION_DETECTOR] Progress: Analyzing vertical conflicts
[2025-10-18 20:53:52] [COLLISION_DETECTOR] Completed: 3 conflicts found
```

### System-Logs

```
[TIMESTAMP] [SYSTEM] Message
```

Beispiel:
```
[2025-10-18 20:53:45] [SYSTEM] Starting MAS Legislative Analysis
[2025-10-18 20:54:30] [SYSTEM] Analysis completed successfully
```

### Planner-Logs

```
[TIMESTAMP] [PLANNER] Message
```

Beispiel:
```
[2025-10-18 20:53:46] [PLANNER] Planning agent sequence...
[2025-10-18 20:53:47] [PLANNER] Selected agents: [collision-detector, constitution-eu-verifier]
```

---

## 🎨 Farben im Terminal

Das Monitoring-Script verwendet ANSI-Farben:

- 🟢 **Grün:** Erfolgreiche Operationen
- 🟡 **Gelb:** Warnungen und Info
- 🔴 **Rot:** Fehler
- 🔵 **Blau:** System-Meldungen
- 🟣 **Magenta:** Agent-Namen
- 🔷 **Cyan:** Datei-Pfade

---

## 📝 Best Practices

### 1. Immer Monitoring laufen lassen

Starten Sie das Monitoring **vor** der Analyse:
```bash
./monitor-analysis.sh &
```

### 2. Logs regelmäßig archivieren

```bash
# Alte Logs komprimieren
tar -czf analysis_logs_$(date +%Y%m%d).tar.gz reports/analysis_*.log
```

### 3. Fehler dokumentieren

Bei Fehlern:
```bash
# Relevante Logs speichern
cp reports/analysis_tsk_failed.log ~/Desktop/error_log.txt
```

### 4. Performance-Analyse

```bash
# Analyse-Dauer extrahieren
grep "Duration\|Time:" reports/analysis_*.log > performance.txt
```

---

## 🔗 Verwandte Dokumentation

- **CLI Logs:** `CLI_LOGS_SOLUTION.md`
- **Auto Cache Cleanup:** `AUTO_CACHE_CLEANUP_SOLUTION.md`
- **Integration Tests:** `testing/integration/README.md`
- **System Status:** `mas_legislative/O3_ENHANCED_SYSTEM_STATUS.md`

---

**Erstellt:** 18. Oktober 2025  
**Status:** ✅ Produktiv  
**Maintainer:** MAS Legislative Team

