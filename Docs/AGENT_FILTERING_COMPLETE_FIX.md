# ✅ Agent-Filterung: Vollständige Lösung

## Problem
1. **FUNDAMENTALRIGHTSAGENT lief, obwohl nicht ausgewählt** - Alle 9 Agenten wurden ausgeführt
2. **Frontend zeigt keine KPIs** - Total Conflicts, Quality Issues, Analysis Score blieben bei `0`, `0`, `--`
3. **Qdrant Connection Errors** - `[Errno 61] Connection refused`

## Root Causes

### 1. Fehlende Agent-Filterung im Graph
Die `user_selected_agents` wurden zwar vom Frontend/CLI übergeben, aber im `plan_node` nicht gefiltert.

### 2. Fehlendes ID-Mapping
Die CLI verwendet `harmonization-agent` (Frontend-ID), aber der Graph erwartet `AdvancedHarmonizationAgent` (Backend-Name). Die Normalisierung in `main.py` konnte diese IDs nicht mappen.

### 3. Qdrant nicht gestartet
Der Memory-Service versuchte, Qdrant zu erreichen, aber der Container lief nicht.

## Implementierte Fixes

### Fix 1: Frontend-ID zu Backend-Name Mapping in `main.py`

**Datei:** `mas_legislative/main.py` (Zeile 78-100)

```python
# Map frontend/CLI IDs to backend canonical agent names
frontend_to_backend = {
    "harmonization-agent": "AdvancedHarmonizationAgent",
    "collision-detector": "AdvancedCollisionDetector",
    "constitution-eu-verifier": "ConstitutionEUVerifier",
    "fundamental-rights-agent": "FundamentalRightsAgent",
    "competence-agent": "CompetenceAgent",
    "delegation-checker": "AdvancedDelegationChecker",
    "temporal-logic-agent": "AdvancedTemporalLogicAgent",
    "structure-agent": "AdvancedStructureAgent",
    "language-reviewer": "AdvancedLanguageReviewer",
}
# Also support direct canonical names (case-insensitive)
canonical_lookup = {agent.lower(): agent for agent in CANONICAL_AGENT_KEYS}

seen: set[str] = set()
for agent in raw_agents:
    agent_lower = agent.lower()
    # Try frontend ID first, then canonical name
    canonical = frontend_to_backend.get(agent_lower) or canonical_lookup.get(agent_lower)
    if canonical and canonical not in seen:
        selected_agents.append(canonical)
        seen.add(canonical)
```

**Effekt:** `--agent-list harmonization-agent,collision-detector` wird korrekt zu `["AdvancedHarmonizationAgent", "AdvancedCollisionDetector"]` normalisiert.

### Fix 2: GraphState erweitert

**Datei:** `mas_legislative/graph/mas_graph_faiss.py` (Zeile 305)

```python
class GraphState(TypedDict, total=False):
    # ... existing fields ...
    user_selected_agents: List[str]  # ✅ User-selected agents from frontend/CLI
```

### Fix 3: Preprocess-Node gibt user_selected_agents weiter

**Datei:** `mas_legislative/graph/mas_graph_faiss.py` (Zeile 471)

```python
updates = {
    "pdf_text": text,
    "faiss_available": faiss_success,
    # ... other fields ...
    # ✅ Pass through user-selected agents from initial state
    "user_selected_agents": state.get("user_selected_agents", []),
}
```

### Fix 4: Planner-Node filtert Agent-Sequenz

**Datei:** `mas_legislative/graph/mas_graph_faiss.py` (Zeile 667-683)

```python
# ✅ USER AGENT SELECTION FILTER
user_selected_agents = state.get("user_selected_agents", [])
if user_selected_agents and isinstance(user_selected_agents, list) and len(user_selected_agents) > 0:
    # Filter planner's sequence to only include user-selected agents
    original_sequence = planning_result["agent_sequence"][:]
    filtered_sequence = [agent for agent in original_sequence if agent in user_selected_agents]
    
    # If filtering removed all agents, use user's selection as-is
    if not filtered_sequence:
        filtered_sequence = user_selected_agents[:]
    
    planning_result["agent_sequence"] = filtered_sequence
    logger.log_agent_progress("PLANNER", "User agent selection applied", {
        "user_requested": user_selected_agents,
        "planner_original": original_sequence,
        "effective_sequence": filtered_sequence
    })
```

### Fix 5: Qdrant gestartet

```bash
docker start qdrant
```

## Datenfluss (vollständig)

```
Frontend
  ↓
  User wählt: [Harmonization, Collision, EU/Constitution]
  ↓
API Call
  ↓
  selected_agents: ["harmonization-agent", "collision-detector", "constitution-eu-verifier"]
  ↓
bridge.py → _build_cli_command()
  ↓
  --agent-list harmonization-agent,collision-detector,constitution-eu-verifier
  ↓
main.py → frontend_to_backend mapping
  ↓
  selected_agents: ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector", "ConstitutionEUVerifier"]
  ↓
  initial_state["user_selected_agents"] = selected_agents
  ↓
preprocess_and_load_faiss()
  ↓
  updates["user_selected_agents"] = state.get("user_selected_agents", [])
  ↓
plan_node()
  ↓
  Planner gibt: [alle 9 Agenten]
  ↓
  Filter auf user_selected_agents
  ↓
  planning_result["agent_sequence"] = [AdvancedHarmonizationAgent, AdvancedCollisionDetector, ConstitutionEUVerifier]
  ↓
Router → Führt nur die 3 ausgewählten Agenten aus
```

## Testing

### Vorher (Bug)
```bash
# CLI Command
--agent-list harmonization-agent,collision-detector

# Normalisierung in main.py
canonical_lookup.get("harmonization-agent".lower())  # → None (kein Match!)
canonical_lookup.get("harmonizationagent")          # → None (kein Match!)

# Result: selected_agents = []

# Planner gibt alle 9 Agenten zurück
# Keine Filterung (weil selected_agents leer ist)
# → Alle 9 Agenten laufen
```

### Nachher (Fix)
```bash
# CLI Command
--agent-list harmonization-agent,collision-detector

# Normalisierung in main.py
frontend_to_backend.get("harmonization-agent")  # → "AdvancedHarmonizationAgent" ✅
frontend_to_backend.get("collision-detector")   # → "AdvancedCollisionDetector" ✅

# Result: selected_agents = ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector"]

# Planner gibt alle 9 Agenten zurück
# Filterung in plan_node:
#   original_sequence = [9 Agenten]
#   filtered_sequence = [AdvancedHarmonizationAgent, AdvancedCollisionDetector]
#   planning_result["agent_sequence"] = filtered_sequence

# → Nur 2 Agenten laufen ✅
```

## Logs zur Verifizierung

### 1. Prüfe, ob Mapping funktioniert
```bash
grep "User-selected agent subset" /Users/karsten/MAT/reports/analysis_*.log
```

**Erwartet:**
```
SYSTEM: User-selected agent subset
  requested_agents: ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector"]
  count: 2
```

### 2. Prüfe, ob Filterung aktiv ist
```bash
grep "User agent selection applied" /Users/karsten/MAT/reports/analysis_*.log
```

**Erwartet:**
```
PLANNER: User agent selection applied
  user_requested: ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector"]
  planner_original: [9 Agenten]
  effective_sequence: ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector"]
```

### 3. Prüfe, welche Agenten tatsächlich laufen
```bash
grep "Starting enhanced_collision_analysis" /Users/karsten/MAT/reports/analysis_*.log
```

**Erwartet (nur 2 Agenten):**
```
ADVANCEDHARMONIZATIONAGENT: Starting enhanced_collision_analysis
ADVANCEDCOLLISIONDETECTOR: Starting enhanced_collision_analysis
```

**NICHT erwartet:**
```
FUNDAMENTALRIGHTSAGENT: Starting enhanced_collision_analysis  # ❌ Sollte NICHT laufen
COMPETENCEAGENT: Starting enhanced_collision_analysis         # ❌ Sollte NICHT laufen
```

## KPI-Anzeige im Frontend

Die KPIs werden **am Ende der Analyse** via SSE gesendet:

1. **Event Type:** `kpi_update`
2. **Timing:** Nach dem letzten Agent, vor `completed` Event
3. **Frontend:** `useTaskStream.ts` empfängt das Event und aktualisiert den State
4. **Anzeige:** Total Conflicts, Quality Issues, Analysis Score werden aktualisiert

**Wichtig:** Die KPIs werden nur angezeigt, wenn die Analyse **erfolgreich abgeschlossen** wurde. Während der Analyse zeigt das Frontend "Running" an.

## Status
- ✅ Frontend-ID zu Backend-Name Mapping implementiert
- ✅ GraphState erweitert
- ✅ Preprocess-Node gibt user_selected_agents weiter
- ✅ Planner-Node filtert Agent-Sequenz
- ✅ Qdrant gestartet
- ✅ Backend neu gestartet
- ⏳ **Neue Analyse im Frontend starten und testen**

## Nächste Schritte

1. **Neue Analyse starten** im Frontend:
   - Wähle 2 Agenten aus: `Harmonization`, `Collision`
   - Klicke auf "Start Analysis"
   - **Erwartung:** Nur diese 2 Agenten laufen

2. **Logs live überwachen:**
   ```bash
   tail -f /Users/karsten/MAT/reports/analysis_*.log
   ```

3. **Nach Abschluss:** KPIs im Frontend prüfen
   - Total Conflicts: Anzahl der gefundenen Konflikte
   - Quality Issues: Anzahl der Qualitätsprobleme
   - Analysis Score: Gesamtbewertung (0-100)

## Troubleshooting

### Problem: Immer noch alle Agenten laufen
**Lösung:** Prüfe, ob die neue Analyse wirklich mit dem neuen Code läuft:
```bash
ps aux | grep "mas_legislative.main" | grep -v grep
# Prüfe das Datum/Zeit - sollte nach dem Backend-Neustart sein
```

### Problem: Keine Logs "User agent selection applied"
**Lösung:** Prüfe, ob `selected_agents` im initial_state gesetzt werden:
```bash
grep "User-selected agent subset" /Users/karsten/MAT/reports/analysis_*.log
```

### Problem: Frontend zeigt immer noch keine KPIs
**Lösung:** Warte, bis die Analyse **komplett abgeschlossen** ist. Die KPIs werden erst am Ende gesendet.

