# 🏛️ MAS Legislative Analysis System

> **Production-Ready Multi-Agent System für deutsche Gesetzesanalyse**

Ein hochmodernes, KI-gestütztes System zur umfassenden Analyse von Gesetzesentwürfen mit FAISS-basierter Architektur, Web-Enhanced Intelligence und Custom Prompt Integration.

![System Status](https://img.shields.io/badge/Status-Production--Ready-brightgreen)
![Architecture](https://img.shields.io/badge/Architecture-FAISS%20%2B%20Multi--Agent-blue)
![Python](https://img.shields.io/badge/Python-3.8%2B-blue)

## 🚀 **Quick Start**

```bash
# 1. Environment Setup
conda activate mat
pip install -r requirements_mat.txt

# 2. Standard Legislative Analysis
python main.py gesetz.pdf

# 3. NIS2-Specific Analysis with Custom Instructions
python main.py nis2_regierungsentwurf_2025.pdf \
  --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555" \
  -o "nis2_analyse.md"

# 4. DSGVO Compliance Check
python main.py datenschutzgesetz.pdf \
  --prompt "Analysiere DSGVO-Compliance und Datenschutz-Grundverordnung"
```

## 🎯 **Key Features**

### ✅ **Revolutionäre FAISS-Architektur**
- **Eliminiert GraphRecursionError** - Robuste, skalierbare PDF-Verarbeitung
- **Direkte semantische Suche** - Intelligente Chunk-Erstellung und Retrieval
- **PDF-zu-Gesetz Vergleiche** - Präzise Abweichungsanalyse zwischen Dokumenten

### ✅ **6 Spezialisierte Analyseagenten**
- 🏛️ **ConstitutionEUVerifier** - Verfassungs- und EU-Rechtskonformität
- ⚔️ **CollisionDetector** - Rechtskollisionen mit bestehendem Bundesrecht
- 📋 **DelegationChecker** - Verordnungsermächtigungen nach Art. 80 GG
- ⏰ **TemporalLogicAgent** - Inkrafttreten und Übergangsregelungen
- 🏗️ **StructureAgent** - Gliederung und Paragraphenfolge
- 📝 **LanguageReviewer** - Sprachqualität und Konsistenz

### ✅ **Intelligent Web-Enhanced Analysis**
- **Tavily Web Search** - Aktuelle Rechtsentwicklungen und Rechtsprechung
- **Intelligente Trigger** - Automatische Entscheidung wann Web-Kontext wertvoll ist
- **Hochwertige Quellen** - Gerichtsentscheidungen, Rechtsdatenbanken, EU-Institutionen

### ✅ **Custom Prompt Integration**
- **CLI Custom Instructions** - Spezifische Analyseanweisungen über `--prompt`
- **Agent-übergreifend** - Alle 6 Agenten berücksichtigen Benutzeranweisungen
- **Fokussierte Berichte** - Strukturierte Ausgabe nach gewünschten Aspekten

### ✅ **Dual Collection Architecture**
- **Qdrant Collections** - `bundesgesetze` + `eu_law` für systematische Recherche
- **Smart Collection Selection** - Intelligente Auswahl basierend auf Dokumentinhalt
- **Confidence-based Retrieval** - Adaptive Suchstrategien je nach Konfidenz

## 🏗️ **System-Architektur**

### **Production-Ready Struktur:**
```
mas_legislative/                    # 25 Dateien, 5 Verzeichnisse
├── main.py                         # 🚀 CLI Entry Point
├── config.py                       # ⚙️ Konfiguration & Environment
├── requirements_mat.txt            # 📦 Dependencies
├── pyproject.toml                  # 📋 Project Setup
├──
├── agents/                         # 🤖 Spezialisierte Analyseagenten
│   ├── base.py                     # Agent-Basisklasse mit Confidence Metrics
│   ├── constitution_eu_verifier.py # Verfassungs-/EU-Recht (Enhanced)
│   ├── collision_detector.py       # Rechtskollisionen
│   ├── delegation_checker.py       # Verordnungsermächtigungen
│   ├── explainer.py               # Berichterstellung (Enhanced)
│   ├── language_reviewer.py       # Sprachqualität
│   ├── planner_agent.py           # Workflow-Orchestrierung
│   ├── structure_agent.py         # Strukturanalyse
│   └── temporal_agent.py          # Zeitliche Regelungen
├──
├── graph/                          # 🔄 Workflow-Architektur
│   └── mas_graph_faiss.py         # FAISS-basierte Pipeline (eliminiert Recursion)
├──
├── tools/                          # 🛠️ Core Infrastructure
│   ├── faiss_pdf_store.py         # 📊 FAISS Vector Store für PDF-Inhalte
│   ├── retrieval.py               # 🔍 Dual Collection Search (Qdrant)
│   ├── tavily_search.py           # 🌐 Web-Enhanced Legal Intelligence
│   ├── pdf_loader.py              # 📄 PDF + Text File Support
│   └── chunker.py                 # ✂️ Intelligente Text-Segmentierung
├──
└── utils/                          # 🔧 Support Functions
    ├── logger.py                   # 📊 Advanced Progress Logging
    └── __init__.py                 # Package Marker
```

### **Workflow-Pipeline:**
```
📄 PDF Input → 🔍 FAISS Vector Store → 🎯 Agent Planning → 🤖 Multi-Agent Analysis → 🌐 Web Enhancement → 📝 Custom Report
```

## 🎛️ **CLI Interface**

### **Basis-Kommandos:**
```bash
# Standard-Analyse
python main.py document.pdf

# Mit Custom Output
python main.py document.pdf -o analysis.md

# Mit spezifischen Anweisungen
python main.py document.pdf --prompt "Fokussiere auf Datenschutz-Aspekte"
```

### **Erweiterte Beispiele:**
```bash
# EU-Richtlinien-Vergleich
python main.py eu_umsetzung.pdf \
  --prompt "Vergleiche mit EU-Richtlinie 2022/2555 und identifiziere Abweichungen"

# Verfassungsrechtlicher Focus
python main.py grundrechte_gesetz.pdf \
  --prompt "Prüfe intensiv auf Verfassungswidrigkeit und Grundrechtsverletzungen"

# KMU-Impact Analysis
python main.py digitalisierung.pdf \
  --prompt "Berücksichtige besonders Auswirkungen auf kleine und mittlere Unternehmen"
```

## 🔧 **Setup & Konfiguration**

### **1. Environment Setup:**
```bash
# Conda Environment aktivieren
conda activate mat

# Dependencies installieren
pip install -r requirements_mat.txt
```

### **2. API-Konfiguration:**
```bash
# .env Datei erstellen/erweitern
echo "OPENAI_API_KEY=sk-..." >> .env
echo "TAVILY_API_KEY=tvly-..." >> .env  # Optional für Web-Enhancement
```

### **3. Qdrant Collections:**
Stelle sicher, dass die Qdrant-Instanz verfügbar ist mit:
- `bundesgesetze` Collection (Deutsche Gesetze)
- `eu_law` Collection (EU-Recht)

## 📊 **Performance & Benefits**

### **Vor FAISS-Architektur:**
- ❌ **GraphRecursionError** nach 25 Chunk-Iterationen
- ❌ **Ineffiziente Wiederholung** bei jedem Chunk
- ❌ **Begrenzte Skalierbarkeit** für große Dokumente
- ❌ **Keine direkten PDF-Vergleiche** möglich

### **Mit FAISS-Architektur:**
- ✅ **Eliminierte Recursion Errors** - Robuste Verarbeitung beliebiger Dokumentgrößen
- ✅ **Direkte semantische Suche** - Präzise Chunk-Retrieval nach Relevanz
- ✅ **Intelligente PDF-Vergleiche** - Abweichungsanalyse zwischen verschiedenen Dokumenten
- ✅ **Web-Enhanced Context** - Integration aktueller Rechtsentwicklungen
- ✅ **Custom Prompt Control** - Benutzergesteuerte Analysefokussierung

## 🎯 **Anwendungsfälle**

### **NIS2-Richtlinie Umsetzung:**
```bash
python main.py nis2_regierungsentwurf_2025.pdf \
  --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555"
```
**Erwartetes Ergebnis:** Strukturierte Abweichungsanalyse mit aktuellen Rechtsentwicklungen

### **AI Act Compliance:**
```bash
python main.py ai_gesetz_entwurf.pdf \
  --prompt "Vergleiche mit AI Act Verordnung (EU) 2024/1689 und identifiziere Umsetzungsdefizite"
```

### **DSGVO-Konformität:**
```bash
python main.py datenschutznovelle.pdf \
  --prompt "Analysiere DSGVO-Compliance und Datenschutz-Grundverordnung"
```

## 📚 **Dokumentation**

- 📋 **[Custom Prompt Integration](CUSTOM_PROMPT_README.md)** - Benutzergesteuerte Analyseanweisungen
- 🏗️ **[FAISS Architecture Success](FAISS_SUCCESS_SUMMARY.md)** - Technische Implementierung und Vorteile
- 🌐 **[Tavily Web Integration](TAVILY_INTEGRATION_README.md)** - Web-Enhanced Legal Intelligence

## 🔄 **Development Workflow**

### **Atomic Design Compliance:**
- **Atoms:** FAISS Store, TavilySearch, Base Components
- **Molecules:** PDF Processing, Search Functions, Agent Methods
- **Organisms:** Enhanced Agents, Collection Search, Web Enhancement
- **Templates:** Workflow Logic, Planning, State Management
- **Pages:** Complete FAISS + Multi-Agent + Web-Enhanced Pipeline

### **Code Quality:**
- ✅ **Production-Ready Codebase** - Alle Test-/Development-Dateien entfernt
- ✅ **Clean Architecture** - Modularer Aufbau nach Atomic Design
- ✅ **Comprehensive Logging** - Detaillierte Progress-Verfolgung
- ✅ **Robust Error Handling** - Graceful Fallbacks für alle Komponenten

## 🚀 **Production-Ready Features**

- 🔒 **Robust & Skalierbar** - FAISS-Architektur eliminiert Recursion-Probleme
- 🧠 **KI-Enhanced** - 6 spezialisierte Agenten mit Custom Prompt Support
- 🌐 **Web-Connected** - Aktuelle Rechtsentwicklungen via Tavily Search
- 📊 **Data-Driven** - Dual Collection (DE/EU) + FAISS PDF Store
- 🎛️ **User-Controlled** - Custom Instructions für fokussierte Analysen
- 📝 **Report-Ready** - Strukturierte Markdown-Ausgabe für direkte Verwendung

---

## 🎉 **Ready for Real-World Usage**

**Das MAS Legislative System ist production-ready für:**
- ✅ **Parlamentarische Gesetzesprüfung**
- ✅ **EU-Richtlinien-Umsetzungsanalyse** 
- ✅ **Verfassungsrechtliche Tiefenprüfung**
- ✅ **Compliance-Bewertung** (DSGVO, NIS2, AI Act)
- ✅ **Stakeholder-Impact-Analysen**
- ✅ **Rechtsvergleichende Studien**

*Entwickelt für MAT - Master of Advanced Technology*  
*Ready for professional legislative analysis* ✨