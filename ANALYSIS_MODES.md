# MAS Legislative - Analysis Modes Erklärt

## Frage: Welcher Analyse-Modus wird verwendet?

### Antwort: **INTELLIGENT Mode (Default)** ⭐

Wenn Sie die Analyse im Frontend starten **ohne explizite Mode-Auswahl**, verwendet das System:

```python
# config.py Zeile 203
DEFAULT_RETRIEVAL_MODE = os.getenv("MAS_RETRIEVAL_MODE", "intelligent").lower()
```

**Jetzt mit UI-Steuerung:** ✅ Mode-Selector im Frontend hinzugefügt!

---

## Die 3 Analyse-Modi im Detail

### 1. Standard Mode (Fast) ⚡

**Wann verwenden:** Schnelle Erstanalyse, Prototyping, einfache Dokumente

**Eigenschaften:**
- `top_k_per_collection`: 8 (weniger Ergebnisse)
- `hybrid_prefetch_multiplier`: 1
- `reranker_topn`: 12
- `rerank_passes`: 1
- `max_retries`: 1
- `enable_deep_web`: False
- `pdf_top_k`: 6

**Performance:**
- ⚡ Schnellste Analyse (~2-3 Minuten)
- Weniger Retrieval-Aufrufe
- Keine Web-Suche
- Gut für einfache Dokumente

**Qualität:**
- Basis-Abdeckung
- Hauptkonflikte werden erkannt
- Weniger Details

---

### 2. Intelligent Mode (Balanced) ⭐ **DEFAULT**

**Wann verwenden:** Standard-Analysen, gute Balance aus Speed & Quality

**Eigenschaften:**
- `top_k_per_collection`: 14 (ausgewogen)
- `hybrid_prefetch_multiplier`: 1
- `reranker_topn`: 30
- `enable_dense_cosine_rescore`: True
- `rerank_passes`: 3 (mehrfaches Reranking!)
- `max_retries`: 4
- `enable_deep_web`: False (nur via Judge-Escalation)
- `pdf_top_k`: 14

**Performance:**
- ⚖️ Ausgewogen (~3-5 Minuten)
- Intelligente Retrieval-Strategie
- Web-Suche nur bei Bedarf (Judge-gesteuert)
- Optimal für die meisten Fälle

**Qualität:**
- ✅ Hohe Abdeckung
- ✅ Präzise Konflikterkennung
- ✅ Judge-driven Escalation
- ✅ Selektive Deep-Web-Recherche

**Besonderheiten:**
- **Judge-gesteuert:** Entscheidet dynamisch, wann mehr Quellen nötig sind
- **Micro-Retries:** Bis zu 4 gezielte Nachbesserungen
- **3 Rerank-Pässe:** Maximale Präzision bei Top-Ergebnissen
- **Cosine Rescore:** Zusätzliche Relevanz-Validierung

---

### 3. Detailed Mode (Thorough) 🔍

**Wann verwenden:** Kritische Dokumente, maximale Abdeckung, wissenschaftliche Analysen

**Eigenschaften:**
- `top_k_per_collection`: 20 (maximum)
- `hybrid_prefetch_multiplier`: 3 (!)
- `reranker_topn`: 80 (!)
- `enable_dense_cosine_rescore`: True
- `rerank_passes`: 3
- `max_retries`: 4
- `enable_deep_web`: **True** (immer aktiv!)
- `pdf_top_k`: 20

**Performance:**
- 🐢 Langsamste Analyse (~5-8 Minuten)
- Maximale Retrieval-Aufrufe
- Immer Web-Suche
- Für komplexe Dokumente

**Qualität:**
- 🏆 Maximale Abdeckung
- 🏆 Alle Konflikte erkannt
- 🏆 Umfassende Quellen
- 🏆 Deep-Web-Recherche immer aktiv

**Besonderheiten:**
- **Prefetch x3:** Holt 3x mehr Kandidaten vor Reranking
- **Reranker TopN 80:** Bewertet 80 Kandidaten (vs 30 bei Intelligent)
- **Deep Web Always:** Tavily-Suche für alle Findings
- **Maximum PAC:** 20 PDF-Chunks pro Query

---

## Vergleichstabelle

| Feature | Standard | Intelligent ⭐ | Detailed |
|---------|----------|---------------|----------|
| **Speed** | ⚡⚡⚡ Fast | ⚡⚡ Balanced | ⚡ Slow |
| **Quality** | ⭐⭐ Basic | ⭐⭐⭐ High | ⭐⭐⭐⭐ Maximum |
| **Top-K** | 8 | 14 | 20 |
| **Reranker** | 12 | 30 | 80 |
| **Rerank Passes** | 1 | 3 | 3 |
| **Retries** | 1 | 4 | 4 |
| **Deep Web** | ❌ Never | 🎯 Judge-driven | ✅ Always |
| **Prefetch** | 1x | 1x | 3x |
| **Use Case** | Quick scan | Standard | Critical docs |
| **Time (NIS2)** | ~2-3 min | ~3-5 min | ~5-8 min |

---

## Wie man den Modus wählt

### Im Frontend (NEU) ✅

**UI-Selector hinzugefügt:**
```
Analysis Focus (Optional)
├─ Analysis Mode: [Dropdown]
│  ├─ Standard (Fast)
│  ├─ Intelligent (Balanced) ⭐ [DEFAULT]
│  └─ Detailed (Thorough)
└─ Analysis Prompt: [Textarea]
```

**Verwendung:**
1. Datei hochladen
2. Mode auswählen (oder Default beibehalten)
3. Optional Prompt eingeben
4. "Start Analysis" klicken

### Via API

```typescript
a2aClient.startTask({
  pdf_ids: ["file_xxx"],
  analysis_prompt: "...",
  flags: {
    pdf: true,
    audit: "full",
    mode: "intelligent"  // oder "standard" / "detailed"
  }
})
```

### Via CLI (direkt)

```bash
python -m mas_legislative.main document.pdf --mode intelligent
# oder
export MAS_RETRIEVAL_MODE=detailed
python -m mas_legislative.main document.pdf
```

---

## Empfehlungen

### Für Normale Analysen
**→ Intelligent Mode** (Default) ⭐

- Beste Balance aus Speed & Quality
- Judge entscheidet dynamisch über Escalation
- Für 90% der Fälle optimal

### Für Schnelle Checks
**→ Standard Mode**

- Wenn Zeit kritisch ist
- Für einfache Dokumente
- Für Prototyping

### Für Kritische Dokumente
**→ Detailed Mode**

- NIS2-Richtlinien-Vergleiche
- Verfassungsrechtliche Tiefenprüfungen
- Wissenschaftliche Analysen
- Wenn maximale Abdeckung wichtiger als Speed

---

## Technische Details

### Intelligent Mode (Default) - Warum Optimal?

**Judge-Driven Escalation:**
```python
# Startet mit 14 Top-K
# Judge prüft Confidence
# Wenn < 0.65: Escalation zu Deep Web
# Wenn Pinpoints fehlen: Targeted Retry
# Wenn Canonical fehlen: Resolver-Pass
```

**3 Rerank-Pässe:**
1. Hybrid Fusion (Dense + Sparse)
2. Cross-Encoder Reranking (Top 30)
3. Dense Cosine Rescore

**Selective Deep Web:**
- Nur wenn Judge es empfiehlt
- Nur für Low-Confidence Findings
- Nur für EU/Constitutional Topics
- Whitelist: EUR-Lex, Curia, BVerfG, juris

**Ergebnis:**
- ✅ Hohe Qualität (vergleichbar mit Detailed)
- ✅ Schneller (keine unnötigen Web-Calls)
- ✅ Intelligent (Judge entscheidet)

---

## Was Passiert Jetzt im Frontend?

### Vorher (Ohne Mode-Selector)
```
User startet Analyse
  → Backend verwendet: intelligent (hardcoded default)
  → Keine Kontrolle vom Frontend
```

### Jetzt (Mit Mode-Selector) ✅
```
User wählt Mode: "detailed"
  → Frontend sendet: flags: { mode: "detailed" }
  → Backend startet: --mode detailed
  → Analyse läuft im gewählten Modus
```

---

## Implementierung

### Backend (bridge.py) ✅
```python
# Zeile 174-177
mode = flags.get("mode")
if isinstance(mode, str) and mode in {"standard", "detailed", "intelligent"}:
    cmd_parts.extend(["--mode", mode])
```

### Frontend (document-upload.tsx) ✅
```typescript
// State
const [analysisMode, setAnalysisMode] = useState<"standard" | "detailed" | "intelligent">("intelligent")

// UI
<Select value={analysisMode} onValueChange={setAnalysisMode}>
  <SelectItem value="standard">Standard (Fast)</SelectItem>
  <SelectItem value="intelligent">Intelligent (Balanced) ⭐</SelectItem>
  <SelectItem value="detailed">Detailed (Thorough)</SelectItem>
</Select>

// API Call
flags: { mode: analysisMode }
```

---

## Zusammenfassung

**Aktuelle Situation:**
- ✅ **Default:** Intelligent Mode
- ✅ **UI-Steuerung:** Jetzt verfügbar (Dropdown)
- ✅ **API-Parameter:** `flags.mode` wird übergeben
- ✅ **Backend:** Verwendet `--mode` Parameter

**Empfehlung:**
- Für normale Nutzung: **Intelligent Mode beibehalten** ⭐
- Für spezielle Fälle: Mode im UI wählen

**Die Integration ist vollständig - User haben jetzt volle Kontrolle über den Analyse-Modus!** ✅

