# Budget-System für Frontend - Analyse & Lösung

## Aktuelle Situation

### Wie Budget im Backend funktioniert

**Supervisor-System** (`mas_legislative/utils/supervisor.py`):
```python
# Budgets pro Agent
{
  "pdf_search_calls": 24,    # FAISS PDF Suchen
  "qdrant_calls": 16,        # Qdrant Collection Queries
  "deep_web_calls": 2,       # Tavily Web-Suche
  "stall_limit": 2           # Max. wiederholte gleiche Anfragen
}
```

### 3 Modi

#### 1. CLI Interactive Mode (Default)
```python
INTERACTIVE_BUDGET_PROMPT = 1  # Default
BUDGET_AUTO_APPROVE = 0
```

**Verhalten:**
- Wenn Budget aufgebraucht → System fragt im Terminal
- User tippt "y" → Extra Budget gewährt
- User tippt "n" → Request abgelehnt

**Problem für Frontend:** ❌ Terminal-Prompt funktioniert nicht im Browser!

#### 2. Auto-Approve Mode
```python
INTERACTIVE_BUDGET_PROMPT = 0
BUDGET_AUTO_APPROVE = 1
```

**Verhalten:**
- Wenn Budget aufgebraucht → Automatisch genehmigt
- +3 pdf_search_calls
- +3 qdrant_calls
- +2 deep_web_calls
- Log: `budget_auto_approved`

**Für Frontend:** ✅ Funktioniert perfekt!

#### 3. Blocked Mode
```python
INTERACTIVE_BUDGET_PROMPT = 0
BUDGET_AUTO_APPROVE = 0
```

**Verhalten:**
- Wenn Budget aufgebraucht → Blockiert
- Log: `budget_request_blocked`
- Analyse stoppt bei Limit

**Für Frontend:** ⚠️ Suboptimal (harte Limits)

---

## Problem im Frontend

### Aktuelle Konfiguration
```
INTERACTIVE_BUDGET_PROMPT = 1  (CLI-Mode)
BUDGET_AUTO_APPROVE = 0        (Keine Auto-Genehmigung)
```

### Was Passiert
1. Agent braucht mehr Budget (z.B. für Pinpoint-Retry)
2. Supervisor prüft: Budget aufgebraucht
3. System versucht interaktiven Prompt → **Hängt** (kein Terminal!)
4. User sieht nichts im Browser
5. Request wird blockiert

### Symptome
- Analyse scheint zu "hängen"
- Agenten erreichen nicht "completed"
- Keine Fehlermeldung (nur `budget_request_blocked` im Log)

---

## Lösung für Frontend

### Option 1: Auto-Approve für Web-Modus ✅ **EMPFOHLEN**

**Setze beim Start via A2A:**
```python
# Wenn Task via Frontend gestartet wird
env["BUDGET_AUTO_APPROVE"] = "1"
env["INTERACTIVE_BUDGET_PROMPT"] = "0"
```

**Vorteile:**
- ✅ Keine User-Interaktion nötig
- ✅ Analyse läuft smooth durch
- ✅ Budgets werden intelligent erhöht
- ✅ Log zeigt was passiert

**Nachteil:**
- Längere Laufzeit möglich (mehr Retries)

### Option 2: Höhere Default-Budgets

**In Config setzen:**
```python
SUPERVISOR_BUDGET_PDF_CALLS = 40  # statt 24
SUPERVISOR_BUDGET_QDRANT_CALLS = 30  # statt 16
SUPERVISOR_BUDGET_WEB_CALLS = 5  # statt 2
```

**Vorteile:**
- ✅ Seltenere Budget-Anfragen
- ✅ Mehr Raum für Quality

**Nachteile:**
- Längere Laufzeit
- Höhere API-Kosten

### Option 3: SSE Budget-Request Events

**Neue SSE-Events:**
```typescript
{
  type: "budget_request",
  data: {
    agent: "collision-detector",
    resource: "qdrant_calls",
    used: 16,
    limit: 16,
    requestedExtra: 3
  }
}
```

**Frontend zeigt Modal:**
```
Agent "Collision Detector" benötigt mehr Qdrant-Abfragen
Aktuell: 16/16 verwendet
Anfrage: +3 zusätzliche Calls

[Genehmigen] [Ablehnen]
```

**Vorteile:**
- ✅ User-Kontrolle
- ✅ Transparenz
- ✅ Flexibel

**Nachteile:**
- Komplex zu implementieren
- User muss aktiv sein

---

## Implementierte Lösung ✅

### Automatische Budget-Genehmigung für Frontend-Starts

**Änderung in `mas_legislative/a2a/bridge.py`:**

```python
async def _runner():
    # ...
    env = os.environ.copy()
    env.setdefault("PYTHONUNBUFFERED", "1")
    
    # Auto-approve budget for web UI (no interactive terminal)
    env["BUDGET_AUTO_APPROVE"] = "1"
    env["INTERACTIVE_BUDGET_PROMPT"] = "0"
    
    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
```

**Effekt:**
- ✅ Alle Budget-Requests werden automatisch genehmigt
- ✅ Analyse läuft smooth durch
- ✅ Keine Hänger
- ✅ Log zeigt `budget_auto_approved` Events

---

## Monitoring im Frontend

### SSE Events für Budget (Optional)

**Parse aus Log-Zeilen:**
```typescript
// In _parse_log_line_to_event
if (line.includes("budget_auto_approved")) {
  return {
    type: "budget_approved",
    data: {
      agent: extractAgent(line),
      resource: extractResource(line),
      extra: extractAmount(line)
    }
  }
}
```

**UI-Anzeige:**
```tsx
{streamState.budgetApprovals.map(approval => (
  <Badge variant="secondary">
    {approval.agent}: +{approval.extra} {approval.resource}
  </Badge>
))}
```

**Benefit:**
- User sieht dass System mehr Resources nutzt
- Transparenz über Kosten
- Debugging-Hilfe

---

## Zusammenfassung

### Aktuelle Situation (Vor Fix)
- ❌ CLI-Mode aktiv (INTERACTIVE_BUDGET_PROMPT=1)
- ❌ Frontend kann nicht promten
- ❌ Budget-Requests blockiert
- ❌ Analyse hängt bei Limits

### Nach Fix (Mit Auto-Approve)
- ✅ Auto-Approve aktiv für Web-Starts
- ✅ Budget wird intelligent erhöht
- ✅ Analyse läuft smooth durch
- ✅ Log zeigt alle Genehmigungen

### Empfehlung
- ✅ **Auto-Approve für Frontend** (Implementiert)
- ⏳ Optional: SSE Budget-Events für Transparenz
- ⏳ Optional: Settings im UI (Budget-Limits konfigurierbar)

---

## Implementierung

**File:** `mas_legislative/a2a/bridge.py` Zeile 59-60

**Vor:**
```python
env = os.environ.copy()
env.setdefault("PYTHONUNBUFFERED", "1")
```

**Nach:**
```python
env = os.environ.copy()
env.setdefault("PYTHONUNBUFFERED", "1")
env["BUDGET_AUTO_APPROVE"] = "1"        # Auto-approve for web UI
env["INTERACTIVE_BUDGET_PROMPT"] = "0"  # No terminal prompts
```

**Status:** ✅ Implementiert, Backend-Neustart nötig

---

## Test

Nach Backend-Neustart:
1. Start Analyse via Frontend
2. Agent erreicht Budget-Limit
3. System genehmigt automatisch
4. Log zeigt: `SUPERVISOR: budget_auto_approved agent=COLLISION_DETECTOR resource=qdrant_calls +3`
5. Analyse läuft weiter
6. Keine Hänger

**Expected:** ✅ Smooth durchlauf ohne User-Interaktion

**Dokumentiert in:** `BUDGET_SYSTEM_FRONTEND.md`

