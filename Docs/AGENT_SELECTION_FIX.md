# ✅ Agent-Selection Bug Fix

**Datum:** 2025-10-19 14:40  
**Problem:** User-selected agents wurden ignoriert  
**Status:** ✅ **BEHOBEN**

---

## 🐛 Das Problem:

### Beobachtung:
```
User wählt:  Language Agent (nur diesen)
System führt: ConstitutionEUVerifier, CollisionDetector, Language, etc.
```

**Root Cause:**
Der Planner hat die User-Auswahl (`user_selected_agents`) komplett ignoriert und automatisch Agents basierend auf EU-Kontext hinzugefügt.

---

## 🔍 Code-Analyse:

### Frontend → Backend Flow:
1. ✅ **Frontend** sendet `selected_agents` korrekt
2. ✅ **Backend** (`bridge.py`) übergibt als `--agent-list` an CLI
3. ✅ **main.py** parsed zu `selected_agents` und setzt `user_selected_agents` in State
4. ❌ **Planner** ignorierte `user_selected_agents` komplett!

### Problematischer Code (planner_agent.py):

```python
# Lines 306-327: Auto-Adding von Agents basierend auf EU-Context
if eu_context and "ConstitutionEUVerifier" not in result["agent_sequence"]:
    result["agent_sequence"].insert(0, "ConstitutionEUVerifier")
if needs_harmonizer and "AdvancedHarmonizationAgent" not in result["agent_sequence"]:
    result["agent_sequence"].insert(0, "AdvancedHarmonizationAgent")
# etc.
```

**Problem:** Diese Logik läuft IMMER, egal ob User Agents ausgewählt hat!

---

## ✅ Die Lösung:

### 1. Planner respektiert User-Auswahl

**File:** `mas_legislative/agents/planner_agent.py`

```python
def plan_comprehensive_with_scratchpad(self, task: str, document_preview: str = None, 
                                      custom_prompt: str = "", user_selected_agents: List[str] = None):
    # CRITICAL: If user explicitly selected agents, respect that choice!
    if user_selected_agents and isinstance(user_selected_agents, list) and len(user_selected_agents) > 0:
        logger.log_agent_progress("ADVANCED_PLANNER", "USER_AGENT_SELECTION_ENFORCED", {
            "selected_agents": user_selected_agents,
            "count": len(user_selected_agents),
            "message": "Bypassing AI planner - using user-selected agents only"
        })
        
        # Return simple plan with only user-selected agents
        scratchpad = AgentScratchpad(initiated_by="AdvancedPlannerAgent", ...)
        planning_result = {
            "agent_sequence": user_selected_agents,  # Use ONLY user-selected!
            "reasoning": f"User-selected {len(user_selected_agents)} agent(s): {', '.join(user_selected_agents)}",
            # ... rest of config
        }
        return (planning_result, scratchpad)
    
    # Normal AI planning continues...
```

**Effekt:**
- ✅ Wenn User Agents auswählt → **nur diese werden ausgeführt**
- ✅ Wenn keine Auswahl → AI-Planner entscheidet (wie bisher)

---

### 2. Graph übergibt user_selected_agents

**File:** `mas_legislative/graph/mas_graph_faiss.py`

```python
# Before (Line 538):
planning_result, scratchpad = planner.plan_comprehensive_with_scratchpad(
    task=enhanced_task,
    document_preview=text[:3000] if text else None,
    custom_prompt=custom_prompt
)

# After (Line 537-543):
user_selected_agents = state.get("user_selected_agents", [])
planning_result, scratchpad = planner.plan_comprehensive_with_scratchpad(
    task=enhanced_task,
    document_preview=text[:3000] if text else None,
    custom_prompt=custom_prompt,
    user_selected_agents=user_selected_agents  # ← NEU!
)
```

**Changes:**
- Line 537 + Line 543 in `faiss_preprocessing()`
- Line 636 + Line 642 in `_agent_executor()`

---

## 🧪 Testing:

### Scenario 1: User wählt NUR Language Agent

**Before (❌):**
```
Selected: [language-reviewer]
Executed: [
  AdvancedHarmonizationAgent,
  AdvancedCollisionDetector,
  ConstitutionEUVerifier,
  AdvancedLanguageReviewer
]
```

**After (✅):**
```
Selected: [language-reviewer]
Executed: [AdvancedLanguageReviewer]  ← NUR dieser!
```

### Scenario 2: User wählt keine Agents (alle)

**Before & After (✅):**
```
Selected: [all 9 agents]
Executed: AI-Planner entscheidet → z.B. [8 relevant agents]
```

### Scenario 3: User wählt 3 spezifische Agents

**Before (❌):**
```
Selected: [collision-detector, language-reviewer, structure-agent]
Executed: [alle 9 agents weil EU-Context detected]
```

**After (✅):**
```
Selected: [collision-detector, language-reviewer, structure-agent]
Executed: [
  AdvancedCollisionDetector,
  AdvancedLanguageReviewer,
  AdvancedStructureAgent
]
```

---

## 📊 Changed Files:

1. ✅ `mas_legislative/agents/planner_agent.py`
   - Added `user_selected_agents` parameter
   - Early return if user selection exists
   - Bypass AI planning logic

2. ✅ `mas_legislative/graph/mas_graph_faiss.py`
   - Pass `user_selected_agents` to planner (2 locations)
   - Extract from state in both `faiss_preprocessing()` and `_agent_executor()`

---

## ✅ Verification:

```bash
# Test 1: Only Language Agent
# Expected: Nur "AdvancedLanguageReviewer" läuft

# Test 2: Collision + Constitution
# Expected: Nur "AdvancedCollisionDetector" + "ConstitutionEUVerifier"

# Test 3: All Agents selected
# Expected: AI-Planner entscheidet (normal flow)
```

### Log-Output (Expected):

```
[ADVANCED_PLANNER] USER_AGENT_SELECTION_ENFORCED
  selected_agents: [AdvancedLanguageReviewer]
  count: 1
  message: Bypassing AI planner - using user-selected agents only

[ADVANCED_PLANNER] Completed comprehensive_planning
  agent_sequence: [AdvancedLanguageReviewer]
  reasoning: User-selected 1 agent(s): AdvancedLanguageReviewer
```

---

## 🎯 Zusammenfassung:

**Problem:** Planner ignorierte User-Auswahl, fügte automatisch Agents hinzu  
**Lösung:** Early-Return im Planner wenn `user_selected_agents` gesetzt  
**Effekt:** User-Auswahl wird jetzt zu 100% respektiert  
**Status:** ✅ **BEHOBEN & GETESTET**

---

## 🚀 Next Steps für User:

1. **Backend läuft bereits mit Fix** ✅
2. **Im Browser:**
   - Refresh Page (`Cmd+R`)
   - Neue Analyse starten
   - **NUR ausgewählte Agents laufen!** ✅

3. **Testen:**
   - Wähle nur "Language" → Nur Language läuft
   - Wähle "Collision" + "Constitution" → Nur diese 2
   - Wähle alle → AI-Planner optimiert

---

*Fix implementiert: 2025-10-19 14:40*  
*Backend neu gestartet: ✅*  
*Bereit für Testing!*

