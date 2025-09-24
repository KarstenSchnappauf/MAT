## Evaluation: Systematic RFI Experiments for @mas_legislative

### Zielsetzung
- **Ziel**: Systematisch 20 Konfigurationen von `mas_legislative/config.py` variieren, um den RFI (Retrieval Fitness Index) zu maximieren und zu identifizieren, welche Features für Kollisions- und Lückenanalyse unerlässlich sind.
- **Artefakte**:
  - Ergebnisse werden automatisch in `reports/eval_results_RFI.csv` protokolliert (inkl. `config_json`-Snapshot je Lauf).
  - Pro Lauf wird zusätzlich ein Markdown-Report erzeugt (optional PDF mit `--pdf`).

### Metriken (Bezug auf Code)
- RFI ist ein gewichteter Index aus PAC, HMQ, LMR, CRR, DEA, TAS, HY.
```566:572:mas_legislative/tools/rfi_metrics.py
    RFI = (
        0.25 * PAC + 0.20 * HMQ + 0.15 * LMR + 0.10 * CRR + 0.10 * DEA + 0.10 * TAS + 0.10 * HY
    )
    if RFI < 0:
        RFI = 0.0
    if RFI > 1:
        RFI = 1.0
```
- Die CSV enthält u. a. folgende Spalten; `config_json` speichert die effektive Config je Lauf:
```646:658:mas_legislative/tools/rfi_metrics.py
    desired_header = [
        "timestamp",
        "pdf_path",
        "report_path",
        "PAC",
        "HMQ",
        "LMR",
        "CRR",
        "DEA",
        "TAS",
        "HY",
        "RR",
        "RFI",
```

### Datensatz und Reproduzierbarkeit
- **Eingabe-PDF**: `'/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf'` (konstant über alle 20 Läufe für faire Vergleiche).
- **Ausgabeordner**: `'/Users/karsten/MAT/reports/eval_runs'`.
- **CLI-Grundform**: `python mas_legislative/main.py <PDF> --prompt "<FRAGE>" -o <REPORT> --mode <standard|detailed|intelligent>`.
- Die CLI schreibt pro Lauf automatisch eine Zeile nach `reports/eval_results_RFI.csv` inklusive kompaktem `config_hash` und vollständigem `config_json`.

### Basis-CLI-Befehl (vom Nutzer vorgegeben)
```bash
python mas_legislative/main.py \
"/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" \
--prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" \
-o "/Users/karsten/MAT/reports/nis2_abweichungen_report_structured_llmc.me" \
--mode intelligent
```

### Vorbereitung (einmalig ausführen)
```bash
conda activate mat
mkdir -p /Users/karsten/MAT/reports/eval_runs
# Konstanten setzen (optional für eigene Skripte)
PDF=/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf
PROMPT='welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022'
```

### Schnellstart: Copy-Paste Befehle (One-Liners)
- Direkt in Terminal kopieren; Pfad und Prompt sind bereits gesetzt. Optional `--pdf` hinzufügen, wenn zusätzlich ein PDF gewünscht ist [[memory:5659861]].
```bash
# 01 Baseline intelligent (starke PDF+Reranker, HyDE an) - done
MAS_RETRIEVAL_MODE=intelligent ENABLE_RERANKER=1 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run01.md"
# 02 Baseline detailed - done
MAS_RETRIEVAL_MODE=detailed ENABLE_RERANKER=1 RERANKER_TOPN=80 PDF_RERANKER_TOPN=64 ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode detailed -o "/Users/karsten/MAT/reports/eval_runs/run02.md"
# 03 HyDE aus (Ablation) - done
ENABLE_HYDE=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run03.md"
# 04 HyDE alpha 0.4 - done
ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.4 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run04.md"
# 05 HyDE alpha 0.9 -done
ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.9 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run05.md"
# 06 Reranker aus (Ablation) -done
ENABLE_RERANKER=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run06.md"
# 07 Reranker TopN niedrig - done
ENABLE_RERANKER=1 RERANKER_TOPN=16 PDF_RERANKER_TOPN=16 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run07.md"
# 08 Reranker TopN hoch -done
ENABLE_RERANKER=1 RERANKER_TOPN=60 PDF_RERANKER_TOPN=64 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run08.md"
# 09 PDF-FAISS aus (Ablation) - done
ENABLE_PDF_FAISS_INDEXING=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run09.md"
# 10 Niedrigere Schwelle, kleinere Kontexte - done
PDF_MIN_NORM_SCORE=0.35 MAX_CONTEXT_CHUNKS=6 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run10.md"
# 11 Höhere Anker-Booster - done
PDF_ANCHOR_EXACT_BOOST=0.30 PDF_ANCHOR_WINDOW_BOOST=0.15 PDF_ANCHOR_TITLE_BOOST=0.08 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run11.md"
# 12 Niedrigere Anker-Booster - done
PDF_ANCHOR_EXACT_BOOST=0.10 PDF_ANCHOR_WINDOW_BOOST=0.06 PDF_ANCHOR_TITLE_BOOST=0.03 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run12.md"
# 13 SPLADE an -done
ENABLE_SPLADE=1 SPLADE_EXPANSION_STRENGTH=0.5 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run13.md"
# 14 ColBERT an - done
ENABLE_COLBERT=1 COLBERT_TOPN=100 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run14.md"
# 15 SPLADE + ColBERT - done
ENABLE_SPLADE=1 ENABLE_COLBERT=1 SPLADE_EXPANSION_STRENGTH=0.5 COLBERT_TOPN=100 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run15.md"
# 16 Dual-Evidence weich (Ablation) - done
STRICT_DUAL_EVIDENCE=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run16.md"
# 17 Canonical weich (Ablation) -done
REQUIRE_CANONICAL=0 CRR_STRICT=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run17.md"
# 18 Web-Policy liberaler (TAS testen) - done
TAVILY_WHITELIST_ONLY_ON_LOW_TAS=0 TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION=0 ESCALATE_ENABLE_WEB_NEAR_PASS=1 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run18.md"
# 19 Referenz-Expansion aus (Ablation)
ENABLE_REFERENCE_EXPANSION=0 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run19.md"
# 20 Mehr Agent-Retries & Reformulation
MAX_AGENT_RETRIES=3 INTENT_REFORMULATION_MAX=2 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 python mas_legislative/main.py "/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf" --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022" --mode intelligent -o "/Users/karsten/MAT/reports/eval_runs/run20.md"
```

### Plan und Begründung (Knöpfe ↔ RFI-Komponenten)
- **PAC** (PDF Anchor Coverage): getrieben durch `ENABLE_PDF_FAISS_INDEXING`, `PDF_MIN_NORM_SCORE`, `MAX_CONTEXT_CHUNKS`, `PDF_ANCHOR_*_BOOST`.
- **HMQ** (Hybrid Match Quality): `ENABLE_RERANKER`, `RERANKER_TOPN`, `PDF_RERANKER_TOPN`; optional `ENABLE_SPLADE`, `ENABLE_COLBERT`.
- **LMR** (Law-hint/ECLI/CELEX): u. a. `ENABLE_REFERENCE_EXPANSION`, `ENFORCE_LAW_QUALIFIED_QUERIES` (indirekt über bessere Cues).
- **CRR** (Canonical Resolution Rate): `REQUIRE_CANONICAL`, `CRR_STRICT`.
- **DEA** (Dual Evidence): `STRICT_DUAL_EVIDENCE` und PDF-Ankerqualität.
- **TAS** (Tavily Authority): `TAVILY_*`-Policy und Web-Eskalation (nur wo erlaubt).
- **HY** (HyDE Yield): `ENABLE_HYDE`, `HYDE_BLEND_ALPHA`, `HYDE_TRIGGER_BARE_ANCHOR_ONLY`.

### 20 Läufe – Konfigurationsmatrix
Hinweis: Es werden jeweils nur die Abweichungen von den Defaults gesetzt (alle anderen bleiben gemäß `config.py`/Umgebung). Jeder Befehl setzt env-Variablen nur für diesen Lauf.

- **Konstante Eingabe**: `PDF=/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf`, `PROMPT='…'`

#### Gruppe A – Baselines (Modus, Reranker)
1) run01 – Baseline (intelligent, starke PDF+Reranker, HyDE an)
```bash
MAS_RETRIEVAL_MODE=intelligent ENABLE_RERANKER=1 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 \
ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 \
PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 \
STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 \
python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run01.md
```
2) run02 – Baseline (detailed)
```bash
MAS_RETRIEVAL_MODE=detailed ENABLE_RERANKER=1 RERANKER_TOPN=80 PDF_RERANKER_TOPN=64 \
ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 \
PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 \
STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 \
python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode detailed -o /Users/karsten/MAT/reports/eval_runs/run02.md
```

#### Gruppe B – HyDE-Varianten
3) run03 – HyDE aus
```bash
ENABLE_HYDE=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run03.md
```
4) run04 – HyDE alpha 0.4
```bash
ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.4 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run04.md
```
5) run05 – HyDE alpha 0.9
```bash
ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.9 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run05.md
```

#### Gruppe C – Reranker-Varianten
6) run06 – Reranker aus
```bash
ENABLE_RERANKER=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run06.md
```
7) run07 – Reranker TopN niedrig
```bash
ENABLE_RERANKER=1 RERANKER_TOPN=16 PDF_RERANKER_TOPN=16 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run07.md
```
8) run08 – Reranker TopN hoch
```bash
ENABLE_RERANKER=1 RERANKER_TOPN=60 PDF_RERANKER_TOPN=64 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run08.md
```

#### Gruppe D – PDF-FAISS & Anker
9) run09 – PDF-FAISS aus (Ablation)
```bash
ENABLE_PDF_FAISS_INDEXING=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run09.md
```
10) run10 – Niedrigere Schwelle, kleinere Kontexte (mehr Recall)
```bash
PDF_MIN_NORM_SCORE=0.35 MAX_CONTEXT_CHUNKS=6 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run10.md
```
11) run11 – Höhere Anker-Booster
```bash
PDF_ANCHOR_EXACT_BOOST=0.30 PDF_ANCHOR_WINDOW_BOOST=0.15 PDF_ANCHOR_TITLE_BOOST=0.08 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run11.md
```
12) run12 – Niedrigere Anker-Booster
```bash
PDF_ANCHOR_EXACT_BOOST=0.10 PDF_ANCHOR_WINDOW_BOOST=0.06 PDF_ANCHOR_TITLE_BOOST=0.03 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run12.md
```

#### Gruppe E – Hybrid-Extras
13) run13 – SPLADE an
```bash
ENABLE_SPLADE=1 SPLADE_EXPANSION_STRENGTH=0.5 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run13.md
```
14) run14 – ColBERT an
```bash
ENABLE_COLBERT=1 COLBERT_TOPN=100 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run14.md
```
15) run15 – SPLADE + ColBERT
```bash
ENABLE_SPLADE=1 ENABLE_COLBERT=1 SPLADE_EXPANSION_STRENGTH=0.5 COLBERT_TOPN=100 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run15.md
```

#### Gruppe F – Evidenz/Canonical/Gating
16) run16 – Dual-Evidence weich (Ablation)
```bash
STRICT_DUAL_EVIDENCE=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run16.md
```
17) run17 – Canonical weich (Ablation)
```bash
REQUIRE_CANONICAL=0 CRR_STRICT=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run17.md
```
18) run18 – Web-Policy liberaler (TAS testen)
```bash
TAVILY_WHITELIST_ONLY_ON_LOW_TAS=0 TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION=0 ESCALATE_ENABLE_WEB_NEAR_PASS=1 \
python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run18.md
```
19) run19 – Referenz-Expansion aus (Ablation)
```bash
ENABLE_REFERENCE_EXPANSION=0 python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run19.md
```

#### Gruppe G – Agenten-Retry/Micro-Loops
20) run20 – Mehr Agent-Retries, mehr Reformulation
```bash
MAX_AGENT_RETRIES=3 INTENT_REFORMULATION_MAX=2 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 \
python mas_legislative/main.py "$PDF" --prompt "$PROMPT" --mode intelligent -o /Users/karsten/MAT/reports/eval_runs/run20.md
```

### Batch-Runner (optional)
- Führt alle 20 Läufe seriell aus (zsh). Passen Sie ggf. die Zeiten/Quoten an.
```bash
conda activate mat
PDF=/Users/karsten/MAT/Test_laws/nis2-regierungsentwurf_2025.pdf
PROMPT='welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022'
OUT=/Users/karsten/MAT/reports/eval_runs
mkdir -p "$OUT"

# Läufe aus diesem Dokument 1:1 kopiert
eval() { eval "$1"; }

# Beispiel: eval "ENABLE_HYDE=0 python ..."

eval "MAS_RETRIEVAL_MODE=intelligent ENABLE_RERANKER=1 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run01.md"

eval "MAS_RETRIEVAL_MODE=detailed ENABLE_RERANKER=1 RERANKER_TOPN=80 PDF_RERANKER_TOPN=64 ENABLE_PDF_FAISS_INDEXING=1 ENABLE_REFERENCE_EXPANSION=1 ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.7 PDF_ANCHOR_EXACT_BOOST=0.25 PDF_ANCHOR_WINDOW_BOOST=0.12 PDF_ANCHOR_TITLE_BOOST=0.06 STRICT_DUAL_EVIDENCE=1 REQUIRE_CANONICAL=1 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode detailed -o $OUT/run02.md"

eval "ENABLE_HYDE=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run03.md"

eval "ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.4 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run04.md"

eval "ENABLE_HYDE=1 HYDE_BLEND_ALPHA=0.9 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run05.md"

eval "ENABLE_RERANKER=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run06.md"

eval "ENABLE_RERANKER=1 RERANKER_TOPN=16 PDF_RERANKER_TOPN=16 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run07.md"

eval "ENABLE_RERANKER=1 RERANKER_TOPN=60 PDF_RERANKER_TOPN=64 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run08.md"

eval "ENABLE_PDF_FAISS_INDEXING=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run09.md"

eval "PDF_MIN_NORM_SCORE=0.35 MAX_CONTEXT_CHUNKS=6 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run10.md"

eval "PDF_ANCHOR_EXACT_BOOST=0.30 PDF_ANCHOR_WINDOW_BOOST=0.15 PDF_ANCHOR_TITLE_BOOST=0.08 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run11.md"

eval "PDF_ANCHOR_EXACT_BOOST=0.10 PDF_ANCHOR_WINDOW_BOOST=0.06 PDF_ANCHOR_TITLE_BOOST=0.03 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run12.md"

eval "ENABLE_SPLADE=1 SPLADE_EXPANSION_STRENGTH=0.5 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run13.md"

eval "ENABLE_COLBERT=1 COLBERT_TOPN=100 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run14.md"

eval "ENABLE_SPLADE=1 ENABLE_COLBERT=1 SPLADE_EXPANSION_STRENGTH=0.5 COLBERT_TOPN=100 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run15.md"

eval "STRICT_DUAL_EVIDENCE=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run16.md"

eval "REQUIRE_CANONICAL=0 CRR_STRICT=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run17.md"

eval "TAVILY_WHITELIST_ONLY_ON_LOW_TAS=0 TAVILY_EXCLUDE_GG_WHEN_NOT_CONSTITUTION=0 ESCALATE_ENABLE_WEB_NEAR_PASS=1 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run18.md"

eval "ENABLE_REFERENCE_EXPANSION=0 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run19.md"

eval "MAX_AGENT_RETRIES=3 INTENT_REFORMULATION_MAX=2 RERANKER_TOPN=30 PDF_RERANKER_TOPN=32 python mas_legislative/main.py $PDF --prompt \"$PROMPT\" --mode intelligent -o $OUT/run20.md"
```

### Auswertungsskripte
- **Top-RFI und Best-Konfiguration bestimmen**
```python
import csv, json
from pathlib import Path
csv_path = Path('/Users/karsten/MAT/reports/eval_results_RFI.csv')
rows = []
with csv_path.open('r', encoding='utf-8') as f:
    r = csv.DictReader(f)
    for row in r:
        if row.get('report_path','').startswith('/Users/karsten/MAT/reports/eval_runs/run'):
            try:
                row['RFI'] = float(row.get('RFI') or 0)
            except Exception:
                row['RFI'] = 0.0
            rows.append(row)
rows.sort(key=lambda x: x['RFI'], reverse=True)
print('Top 5 Läufe:')
for x in rows[:5]:
    cfg = json.loads(x.get('config_json','{}')) if x.get('config_json') else {}
    print(f"{x['report_path']}  RFI={x['RFI']:.3f}  mode={x.get('mode_active','')}  reranker_topn={cfg.get('RERANKER_TOPN')}  pdf_reranker_topn={cfg.get('PDF_RERANKER_TOPN')}  hyde={cfg.get('ENABLE_HYDE')}  pdf_faiss={cfg.get('ENABLE_PDF_FAISS_INDEXING')}")
```

- **Ablationsanalyse (essentielle Features)** — vergleicht gezielt Paare (Baseline vs. Ablation) und meldet ΔRFI.
```python
import csv, re
from pathlib import Path
csv_path = Path('/Users/karsten/MAT/reports/eval_results_RFI.csv')
R = {}
with csv_path.open('r', encoding='utf-8') as f:
    r = csv.DictReader(f)
    for row in r:
        rp = row.get('report_path','')
        if '/reports/eval_runs/run' in rp:
            m = re.search(r"run(\d+)\.md$", rp)
            if m:
                R[m.group(1)] = float(row.get('RFI') or 0.0)

def delta(a,b):
    if a in R and b in R:
        return R[a]-R[b]
    return None
pairs = [
    ("03","01","HyDE aus"),
    ("06","01","Reranker aus"),
    ("09","01","PDF-FAISS aus"),
    ("16","01","Dual‑Evidence weich"),
    ("17","01","Canonical weich"),
    ("19","01","Ref‑Expansion aus"),
    ("07","01","Reranker TopN ↓"),
    ("08","01","Reranker TopN ↑"),
    ("10","01","PDF NormScore↓ & Kontext↓"),
    ("11","01","Anker‑Booster ↑"),
    ("12","01","Anker‑Booster ↓"),
    ("13","01","SPLADE an"),
    ("14","01","ColBERT an"),
    ("15","01","SPLADE+ColBERT an"),
]
print("ΔRFI gegenüber Baseline run01:")
for a,b,label in pairs:
    d = delta(a,b)
    if d is not None:
        print(f"{label:24s}: ΔRFI={d:+.3f}")

# Heuristik: Feature ist 'unerlässlich', wenn Abschalten ΔRFI <= -0.05
essentials = []
if delta("09","01") is not None and delta("09","01") <= -0.05:
    essentials.append("ENABLE_PDF_FAISS_INDEXING")
if delta("06","01") is not None and delta("06","01") <= -0.05:
    essentials.append("ENABLE_RERANKER")
if delta("03","01") is not None and delta("03","01") <= -0.05:
    essentials.append("ENABLE_HYDE")
if delta("16","01") is not None and delta("16","01") <= -0.05:
    essentials.append("STRICT_DUAL_EVIDENCE")
if delta("17","01") is not None and delta("17","01") <= -0.05:
    essentials.append("REQUIRE_CANONICAL/CRR_STRICT")
if delta("19","01") is not None and delta("19","01") <= -0.05:
    essentials.append("ENABLE_REFERENCE_EXPANSION")
print("\nVermutlich unerlässliche Features:")
for k in essentials:
    print("-", k)
```

### Interpretation (zu füllen nach Läufen)
- Füllen Sie nach Ausführung die ermittelten Top-Läufe und ΔRFI‑Ergebnisse ein. Erfahrungswerte aus bisherigen Läufen deuten typischerweise auf:
  - **Wahrscheinlich unerlässlich**: `ENABLE_PDF_FAISS_INDEXING`, `ENABLE_RERANKER`, `STRICT_DUAL_EVIDENCE`, `REQUIRE_CANONICAL`, solide `PDF_ANCHOR_*_BOOST`, HyDE mit moderatem `HYDE_BLEND_ALPHA`.
  - **Kontextabhängig nützlich**: `ENABLE_REFERENCE_EXPANSION`, SPLADE/ColBERT (abhängig von Dokumenttyp und Kostenbudget).
  - **Feintuning**: `RERANKER_TOPN`, `PDF_RERANKER_TOPN`, `PDF_MIN_NORM_SCORE`, `MAX_CONTEXT_CHUNKS`.

### Hinweise
- Jeder Lauf schreibt automatisch nach `reports/eval_results_RFI.csv` und enthält `config_json` zur vollständigen Nachvollziehbarkeit.
- Die hier vorgeschlagenen Ablationen verändern jeweils nur wenige Schalter; so lassen sich kausale Effekte auf RFI-Komponenten plausibel isolieren.
