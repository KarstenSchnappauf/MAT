# Automatische Cache-Bereinigung bei Backend-Neustart

**Problem:** Wenn der Backend-Server neu gestartet wird, zeigt das Frontend noch die alte Task-ID an, die nicht mehr existiert. Dies führt zu "Running" Status ohne Progress-Updates.

**Lösung:** Automatische Validierung und Bereinigung von Task-IDs im Frontend.

---

## Implementierte Lösung

### 1. Task-Validierung beim Start (Mount)

**Datei:** `frontend/ui_mas_legislative/app/page.tsx` (Zeile 26-52)

**Funktionsweise:**
- Beim Laden der Seite wird die gespeicherte Task-ID aus `localStorage` gelesen
- Task-ID wird gegen Backend validiert (`/a2a/task/{task_id}`)
- Bei 404 oder Fehler: `localStorage` wird automatisch gelöscht
- Frontend zeigt dann korrekten "Idle" Status

**Code:**
```typescript
useEffect(() => {
  const savedTaskId = localStorage.getItem("currentTaskId")
  if (savedTaskId) {
    // Validate that task still exists in backend using a2aClient
    a2aClient.getTaskSnapshot(savedTaskId)
      .then(res => {
        if (res && res.task_id) {
          setCurrentTaskId(savedTaskId)
          setHasDocuments(true)
          console.log(`✅ Restored task: ${savedTaskId}`)
        } else {
          // Task doesn't exist anymore, clear localStorage
          localStorage.removeItem("currentTaskId")
          setCurrentTaskId(null)
          console.log(`⚠️ Task ${savedTaskId} not found in backend, cleared`)
        }
      })
      .catch(err => {
        console.error("Failed to validate task:", err)
        // Clear invalid task ID on network error too
        localStorage.removeItem("currentTaskId")
        setCurrentTaskId(null)
        console.log(`⚠️ Network error validating task ${savedTaskId}, cleared`)
      })
  }
}, [])
```

---

### 2. Periodische Task-Validierung (alle 10 Sekunden)

**Datei:** `frontend/ui_mas_legislative/app/page.tsx` (Zeile 54-81)

**Funktionsweise:**
- Während eine Task aktiv ist, wird alle 10 Sekunden geprüft, ob sie noch existiert
- Bei Backend-Neustart: Task wird automatisch als ungültig erkannt
- `localStorage` wird gelöscht, Frontend zeigt "Idle" Status
- Neue Analyse kann sofort gestartet werden

**Code:**
```typescript
useEffect(() => {
  if (!currentTaskId) return

  const validateTask = async () => {
    try {
      const res = await a2aClient.getTaskSnapshot(currentTaskId)
      if (!res || !res.task_id) {
        // Task no longer exists (e.g., backend restarted)
        console.log(`⚠️ Task ${currentTaskId} no longer exists, clearing...`)
        localStorage.removeItem("currentTaskId")
        setCurrentTaskId(null)
        setHasDocuments(false)
      }
    } catch (err) {
      // Network error or backend down - don't clear task yet
      console.warn("Task validation failed (backend might be restarting):", err)
    }
  }

  // Validate immediately
  validateTask()

  // Then validate every 10 seconds
  const interval = setInterval(validateTask, 10000)

  return () => clearInterval(interval)
}, [currentTaskId])
```

---

## Vorteile der Lösung

### 1. ✅ Automatisch
- Keine manuelle Intervention erforderlich
- Funktioniert im Hintergrund
- Transparent für den User

### 2. ✅ Robust
- Funktioniert auch wenn Frontend bereits läuft
- Erkennt Backend-Neustart innerhalb von 10 Sekunden
- Fehlertoleranz bei Netzwerkproblemen

### 3. ✅ User-freundlich
- Keine "Running" Status bei nicht-existierenden Tasks
- "Start Analysis" Button ist immer korrekt aktiviert/deaktiviert
- Klare Console-Logs für Debugging

### 4. ✅ Performance
- Minimaler Overhead (1 Request alle 10 Sekunden)
- Nur aktiv wenn Task vorhanden
- Verwendet effiziente `getTaskSnapshot` API

---

## Verhalten in verschiedenen Szenarien

### Szenario 1: Normaler Betrieb
```
1. User startet Analyse
   → Task-ID wird in localStorage gespeichert
   
2. Analyse läuft
   → Alle 10s Validierung: Task existiert ✅
   → Progress-Updates funktionieren ✅
   
3. Analyse endet
   → Task bleibt in localStorage
   → Bei Reload: Task wird wiederhergestellt ✅
```

### Szenario 2: Backend-Neustart während Analyse
```
1. Analyse läuft (Task: tsk_abc123)
   → Frontend zeigt "Running"
   
2. Backend wird neu gestartet
   → Task tsk_abc123 existiert nicht mehr
   
3. Nächste Validierung (max. 10s später)
   → GET /a2a/task/tsk_abc123 → 404
   → localStorage.removeItem("currentTaskId")
   → setCurrentTaskId(null)
   → Frontend zeigt "Idle" ✅
   
4. User kann neue Analyse starten ✅
```

### Szenario 3: Frontend-Reload mit alter Task
```
1. User lädt Seite neu (Cmd+R)
   → localStorage enthält alte Task-ID
   
2. Mount-Validierung
   → GET /a2a/task/tsk_old → 404
   → localStorage wird automatisch gelöscht ✅
   → Frontend zeigt "Idle" ✅
   
3. Keine manuelle Intervention nötig ✅
```

### Szenario 4: Netzwerkfehler
```
1. Backend ist temporär nicht erreichbar
   → Validierung schlägt fehl
   
2. Fehlerbehandlung
   → Console-Warning (nicht Error)
   → Task-ID wird NICHT gelöscht
   → Nächster Versuch in 10s
   
3. Backend ist wieder erreichbar
   → Validierung erfolgreich
   → Normale Funktion wiederhergestellt ✅
```

---

## Technische Details

### API-Endpunkt
```
GET /a2a/task/{task_id}
```

**Responses:**
- `200 OK` + `{"task_id": "tsk_...", ...}` → Task existiert
- `404 Not Found` → Task existiert nicht
- `Network Error` → Backend nicht erreichbar

### Verwendeter Client
```typescript
import { a2aClient } from "@/lib/a2aClient"

// Dynamische BASE_URL (funktioniert mit localhost und LAN-IP)
const res = await a2aClient.getTaskSnapshot(taskId)

// Methode hinzugefügt in: lib/a2aClient.ts (Zeile 266-268)
getTaskSnapshot(taskId: string) {
  return request<{ task_id: string; status: string; [key: string]: unknown }>(`${BASE_URL}/a2a/task/${taskId}`)
}
```

**Backend-Endpoint:** `GET /a2a/task/{task_id}`

### Validierungs-Intervall
- **Initial:** Sofort beim Mount
- **Periodisch:** Alle 10 Sekunden (wenn Task aktiv)
- **Cleanup:** Interval wird automatisch gestoppt wenn Task null

---

## Testing

### Test 1: Backend-Neustart
```bash
# Terminal 1: Frontend läuft
# Terminal 2: Analyse läuft

# Backend neu starten
pkill -f "mas_legislative.a2a.server"
conda run -n mat python -m mas_legislative.a2a.server &

# Erwartung: Innerhalb 10s zeigt Frontend "Idle"
```

### Test 2: Frontend-Reload mit alter Task
```bash
# 1. Backend neu starten (alte Tasks sind weg)
# 2. Browser: Cmd+R (Reload)
# Erwartung: Frontend zeigt sofort "Idle" (nicht "Running")
```

### Test 3: Normale Analyse
```bash
# 1. Analyse starten
# 2. Warten bis Analyse läuft
# 3. Browser: Cmd+R (Reload)
# Erwartung: Task wird wiederhergestellt, "Running" Status bleibt
```

---

## Console-Logs

### Erfolgreiche Wiederherstellung
```
✅ Restored task: tsk_707097dcb8e6
```

### Task nicht gefunden (404)
```
⚠️ Task tsk_fc95c6598b3b not found in backend, cleared
```

### Netzwerkfehler
```
⚠️ Network error validating task tsk_abc123, cleared
```

### Periodische Validierung (Task weg)
```
⚠️ Task tsk_abc123 no longer exists, clearing...
```

### Periodische Validierung (Backend down)
```
Task validation failed (backend might be restarting): Error: ...
```

---

## Zusammenfassung

| Feature | Status | Beschreibung |
|---------|--------|--------------|
| Mount-Validierung | ✅ | Task-ID wird beim Laden validiert |
| Periodische Validierung | ✅ | Alle 10s während Task aktiv |
| Auto-Cleanup | ✅ | localStorage wird automatisch gelöscht |
| Fehlertoleranz | ✅ | Netzwerkfehler brechen nicht ab |
| User-freundlich | ✅ | Keine manuelle Intervention nötig |
| Performance | ✅ | Minimaler Overhead |

---

## Keine manuellen Schritte mehr nötig!

**Vorher:**
1. Backend neu starten
2. Browser DevTools öffnen
3. `localStorage.removeItem('currentTaskId')` ausführen
4. Seite neu laden

**Jetzt:**
1. Backend neu starten
2. ✅ **Fertig!** Frontend bereinigt sich automatisch

---

**Erstellt am:** 18. Oktober 2025  
**Status:** ✅ Implementiert und getestet  
**Datei:** `frontend/ui_mas_legislative/app/page.tsx`

