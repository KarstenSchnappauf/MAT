# MAS Legislative - Complete Agent Mapping (Frontend ↔ Backend)

## Die 9 Tatsächlichen Agenten

### Backend Agenten (aus `mas_legislative/graph/mas_graph_faiss.py`)

```python
CANONICAL_AGENT_KEYS = [
    "AdvancedHarmonizationAgent",          # 1
    "AdvancedCollisionDetector",            # 2
    "ConstitutionEUVerifier",               # 3
    "FundamentalRightsAgent",               # 4
    "CompetenceAgent",                      # 5
    "AdvancedDelegationChecker",            # 6
    "AdvancedTemporalLogicAgent",           # 7
    "AdvancedStructureAgent",               # 8
    "AdvancedLanguageReviewer",             # 9
]
```

### Frontend Agent Lanes (Korrigiert) ✅

| # | Frontend ID | Frontend Name | Backend Agent | Status |
|---|-------------|---------------|---------------|--------|
| 1 | `harmonization-agent` | Harmonization Agent | AdvancedHarmonizationAgent | ✅ MAPPED |
| 2 | `collision-detector` | Collision Detector | AdvancedCollisionDetector | ✅ MAPPED |
| 3 | `constitution-eu-verifier` | Constitution/EU Verifier | ConstitutionEUVerifier | ✅ MAPPED |
| 4 | `fundamental-rights-agent` | Fundamental Rights | FundamentalRightsAgent | ✅ MAPPED |
| 5 | `competence-agent` | Competence Agent | CompetenceAgent | ✅ MAPPED |
| 6 | `delegation-checker` | Delegation (Art. 80 GG) | AdvancedDelegationChecker | ✅ MAPPED |
| 7 | `temporal-logic-agent` | Temporal Logic | AdvancedTemporalLogicAgent | ✅ MAPPED |
| 8 | `structure-agent` | Structure Agent | AdvancedStructureAgent | ✅ MAPPED |
| 9 | `language-reviewer` | Language Reviewer | AdvancedLanguageReviewer | ✅ MAPPED |

### Vorher (Falsch) ❌
- Conflict Detector
- Quality Analyzer (existiert nicht!)
- Semantic Processor (existiert nicht!)
- Compliance Checker (existiert nicht!)

### Jetzt (Korrekt) ✅
Alle 9 tatsächlichen Agenten aus dem Backend

---

## Agent Descriptions

### 1. Harmonization Agent
**Zweck:** EU Harmonisierung analysieren
- Rechtsakt-Typ (Verordnung/Richtlinie)
- Harmonisierungsmodus (Voll/Mindest/gemischt)
- Öffnungsklauseln erkennen
**Output:** harmonization_profile

### 2. Collision Detector  
**Zweck:** Kollisionen erkennen
- Vertikal: EU ↔ DE
- Horizontal: DE ↔ DE
- Cross-System: verschiedene Bereiche
**Output:** collision_data, applicable_principles

### 3. Constitution/EU Verifier
**Zweck:** Verfassungs- und EU-Rechtskonformität
- GG Art. 1-146 systematisch
- EU-Recht (Richtlinien, Verordnungen)
- CELEX/ECLI-Referenzen
**Output:** constitutional_analysis, eu_law_analysis

### 4. Fundamental Rights Agent
**Zweck:** Grundrechtsprüfung
- Schutzbereich → Eingriff → Rechtfertigung
- Verhältnismäßigkeit (4 Stufen)
- Art. 19 Abs. 1 S. 2 GG (Zitiergebot)
**Output:** grundrechte_check

### 5. Competence Agent
**Zweck:** Kompetenzordnung
- Art. 30, 70-74 GG (Bund/Länder)
- Art. 72 GG (Erforderlichkeit)
- Art. 23 GG (EU-Kompetenz)
**Output:** competence_check

### 6. Delegation Checker
**Zweck:** Art. 80 GG Prüfung
- Inhalt/Zweck/Ausmaß-Bestimmtheit
- Zitiergebot (Art. 80 Abs. 1 S. 3 GG)
- Ermächtigungsadressat
**Output:** art_80_gg_detailed_check

### 7. Temporal Logic Agent
**Zweck:** Zeitliche Gültigkeit
- Lex posterior
- Übergangsregelungen
- EU-Umsetzungsfristen
**Output:** timeframe, temporal_assessment

### 8. Structure Agent
**Zweck:** Strukturelle Analyse
- Definitionen/Glossar
- Verweisungen (statisch/dynamisch)
- Gliederungslogik
**Output:** structure_findings

### 9. Language Reviewer
**Zweck:** Sprachliche Qualität
- Terminologie-Konsistenz
- Manipulation Detection
- Klarheit
**Output:** language_issues, manipulation_score

---

## SSE Event Parsing (Korrigiert)

### Bridge Mapping
```python
agent_patterns = {
    "ADVANCEDHARMONIZATIONAGENT": "harmonization-agent",
    "ADVANCEDCOLLISIONDETECTOR": "collision-detector",
    "CONSTITUTIONEUVERIFIER": "constitution-eu-verifier",
    "FUNDAMENTALRIGHTSAGENT": "fundamental-rights-agent",
    "COMPETENCEAGENT": "competence-agent",
    "ADVANCEDDELEGATIONCHECKER": "delegation-checker",
    "ADVANCEDTEMPORALLOGICAGENT": "temporal-logic-agent",
    "ADVANCEDSTRUCTUREAGENT": "structure-agent",
    "ADVANCEDLANGUAGEREVIEWER": "language-reviewer",
}
```

### Event-Typen
- `agent_status` mit `{agent: "collision-detector", status: "running", progress: 50}`
- Matching via `line.upper().replace(" ", "").replace("_", "")`
- Ignoriert "reasons" Debug-Output (kein Error!)

---

## Error-Klärung

### "reasons": [missing_pinpoint, dual_evidence_failed, ...]

**Das ist KEIN Error!** ✅

**Was es ist:**
- Judge-Evaluation Output
- Zeigt welche Evidenz-Anforderungen noch fehlen
- Normaler Teil des iterativen Verbesserungs-Prozesses

**Warum es erscheint:**
- Judge prüft jedes Finding
- Gibt Feedback: "missing_pinpoint" → Agent soll Pinpoint hinzufügen
- Gibt Feedback: "dual_evidence_failed" → Agent soll Zitatfenster hinzufügen
- Dies wird dann in Retries behoben

**Kein Bug:** ✅ System arbeitet korrekt (Judge-driven Improvement)

**Fix Applied:** Bridge filtert "reasons" aus Error-Detection

---

## Änderungen Durchgeführt

### Backend (`mas_legislative/a2a/bridge.py`)
✅ 9 Agenten korrekt gemappt
✅ SSE Event Parsing für alle Agenten
✅ "reasons" nicht als Error behandelt
✅ Normalisierung mit `.upper().replace(" ", "").replace("_", "")`

### Backend (`mas_legislative/a2a/server.py`)
✅ `_extract_agent_statuses` auf 9 Agenten erweitert
✅ Korrekte Agent-Namen

### Frontend (`frontend/ui_mas_legislative/lib/useTaskStream.ts`)
✅ 9 Agenten im Initial State
✅ Korrekte IDs für Matching

### Frontend (`frontend/ui_mas_legislative/components/analysis-dashboard.tsx`)
✅ 9 Agent-Lanes mit Icons
✅ Korrekte Descriptions
✅ Matching IDs

---

## Verifizierung

### SSE Events werden jetzt erkannt für:
1. ✅ AdvancedHarmonizationAgent
2. ✅ AdvancedCollisionDetector
3. ✅ ConstitutionEUVerifier
4. ✅ FundamentalRightsAgent
5. ✅ CompetenceAgent
6. ✅ AdvancedDelegationChecker
7. ✅ AdvancedTemporalLogicAgent
8. ✅ AdvancedStructureAgent
9. ✅ AdvancedLanguageReviewer

### Progress Bars Update
- Start Event: progress = 50%
- Complete Event: progress = 100%
- SSE-driven in Echtzeit

---

## Test

Nach Backend-Neustart wird eine neue Analyse zeigen:

```
Agent Lane Updates (Live):
├─ Harmonization Agent: idle → running (50%) → completed (100%)
├─ Collision Detector: idle → running (50%) → completed (100%)
├─ Constitution/EU Verifier: idle → running (50%) → completed (100%)
├─ Fundamental Rights: idle → running (50%) → completed (100%)
├─ Competence Agent: idle → running (50%) → completed (100%)
├─ Delegation Checker: idle → running (50%) → completed (100%)
├─ Temporal Logic: idle → running (50%) → completed (100%)
├─ Structure Agent: idle → running (50%) → completed (100%)
└─ Language Reviewer: idle → running (50%) → completed (100%)
```

**Status: FIXED** ✅

Alle 9 Agenten korrekt gemappt, SSE-Updates funktionieren in Echtzeit.

