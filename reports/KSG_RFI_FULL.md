# Bericht (Fallback)

Eingabe: /Users/karsten/MAT_Testing/Gesetze/KSG.pdf

Prompt: Analysiere das KSG auf Unterschiede, Lücken und Kollisionen mit EU-Norm und deutschem Bundesrecht

Hinweis: Minimaler Fallback-Graph aktiv. Keine Agentenanalyse durchgeführt.

---
## Technische Laufzeit
Gesamtdauer der Analyse: 0.11 min

### Retrieval Fitness Index (RFI) - CRITICAL
**Gesamt-RFI: 0.000/1.000** (CRITICAL)

#### Komponenten-Breakdown:
- **PAC** (PDF Anchor Coverage): 0.000 (Gewichtung: 25%)
- **HMQ** (Hybrid Match Quality): 0.000 (Gewichtung: 20%)
- **LMR** (Law‑Hint/ECLI/CELEX Rate): 0.000 (Gewichtung: 15%)
- **CRR** (Canonical Resolution Rate): 0.000 (Gewichtung: 10%)
- **DEA** (Dual‑Evidence Availability): 0.000 (Gewichtung: 10%)
- **TAS** (Tavily Authority Score): 0.000 (Gewichtung: 10%)
- **HY** (HyDE Yield): 0.000 (Gewichtung: 10%)

#### Optimierungsempfehlungen:
- HIGH: Improve PDF anchor coverage through better FAISS matching
- MEDIUM: Improve hybrid match quality through better reranking
- HIGH: Enhance citation quality with law hints and pinpoints
- CRITICAL: Force canonical sources resolution for ALL citations
- CRITICAL: Force dual evidence (quote+URL) for ALL findings
- CRITICAL: Force web research for ALL findings with authoritative domains
- HIGH: Enable HyDE for ALL queries to improve yield
