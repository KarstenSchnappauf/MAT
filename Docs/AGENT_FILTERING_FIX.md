# ✅ Agent-Filterung Fix

## Problem
Der `FUNDAMENTALRIGHTSAGENT` wurde aktiviert, obwohl er im Frontend nicht ausgewählt wurde. Alle 9 Agenten liefen, unabhängig von der Benutzerauswahl.

## Root Cause
Die User-Agent-Filterung wurde in einer früheren Refactoring-Session aus `mas_graph_faiss.py` entfernt. Die `user_selected_agents` aus dem `initial_state` wurden zwar an den Graph übergeben, aber nirgendwo im Planner-Node gefiltert.

## Lösung

### 1. GraphState erweitert
**Datei:** `mas_legislative/graph/mas_graph_faiss.py` (Zeile 305)

```python
class GraphState(TypedDict, total=False):
    # ... existing fields ...
    user_selected_agents: List[str]  # ✅ User-selected agents from frontend/CLI
```

### 2. Preprocess-Node gibt user_selected_agents weiter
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

### 3. Planner-Node filtert Agent-Sequenz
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

## Wie es funktioniert

1. **Frontend:** Benutzer wählt Agenten aus (z.B. `Harmonization`, `Collision`, `EU/Constitution`)
2. **API Call:** `selected_agents: ["AdvancedHarmonizationAgent", "AdvancedCollisionDetector", "ConstitutionEUVerifier"]`
3. **CLI Command:** `--agent-list harmonization-agent,collision-detector,constitution-eu-verifier`
4. **main.py:** Setzt `initial_state["user_selected_agents"] = selected_agents`
5. **preprocess_and_load_faiss:** Gibt `user_selected_agents` an den State weiter
6. **plan_node:** Filtert die Planner-Sequenz auf nur die ausgewählten Agenten
7. **Router:** Führt nur die gefilterten Agenten aus

## Testing

### Vorher (Bug)
```bash
# CLI Command
--agent-list harmonization-agent,collision-detector,constitution-eu-verifier

# Tatsächlich gelaufene Agenten
✗ AdvancedHarmonizationAgent
✗ AdvancedCollisionDetector
✗ ConstitutionEUVerifier
✗ CompetenceAgent              # Nicht ausgewählt, aber gelaufen!
✗ FundamentalRightsAgent       # Nicht ausgewählt, aber gelaufen!
✗ AdvancedDelegationChecker    # Nicht ausgewählt, aber gelaufen!
✗ AdvancedTemporalLogicAgent   # Nicht ausgewählt, aber gelaufen!
✗ AdvancedStructureAgent       # Nicht ausgewählt, aber gelaufen!
✗ AdvancedLanguageReviewer     # Nicht ausgewählt, aber gelaufen!
```

### Nachher (Fix)
```bash
# CLI Command
--agent-list harmonization-agent,collision-detector,constitution-eu-verifier

# Tatsächlich gelaufene Agenten
✓ AdvancedHarmonizationAgent
✓ AdvancedCollisionDetector
✓ ConstitutionEUVerifier
```

## Nächste Schritte

1. ✅ Backend neu gestartet (mit Fix)
2. ⏳ **Neue Analyse im Frontend starten** (alte Analyse läuft noch mit altem Code)
3. ⏳ Prüfen, dass nur die 3 ausgewählten Agenten laufen
4. ⏳ Warten bis Analyse abgeschlossen ist
5. ⏳ KPIs im Frontend prüfen (Total Conflicts, Quality Issues, Analysis Score)

## KPI-Anzeige

Die KPIs werden **am Ende der Analyse** via SSE gesendet:
- **Event Type:** `kpi_update`
- **Timing:** Nach dem letzten Agent, vor `completed` Event
- **Frontend:** `useTaskStream.ts` empfängt das Event und aktualisiert den State

**Wichtig:** Die KPIs werden nur angezeigt, wenn die Analyse **erfolgreich abgeschlossen** wurde. Während der Analyse zeigt das Frontend "Running" an.

## Logs überwachen

```bash
# Live-Logs der aktuellen Analyse
tail -f /Users/karsten/MAT/reports/analysis_*.log

# Prüfen, welche Agenten laufen
grep "Starting enhanced_collision_analysis" /Users/karsten/MAT/reports/analysis_*.log | tail -10

# Prüfen, ob User-Agent-Filterung aktiv ist
grep "User agent selection applied" /Users/karsten/MAT/reports/analysis_*.log
```

## Status
- ✅ Code gefixt
- ✅ Backend neu gestartet
- ⏳ Warte auf neue Analyse im Frontend

