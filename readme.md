# MAT - Multi-Agent Legislative Analysis System

Ein fortschrittliches Multi-Agent-System zur automatisierten Analyse von Gesetzentwürfen und rechtlichen Dokumenten.

## 🚀 Features

- **Multi-Agent Architecture**: Spezialisierte AI-Agenten für verschiedene Aspekte der Rechtsanalyse
- **Hybrid Search**: Kombiniert semantische (dense) und keyword-basierte (sparse) Vektorsuche
- **Intelligent Chunking**: Intelligente Textaufteilung mit Kontext-Erhaltung
- **German Laws Database**: Optimierte Verarbeitung deutscher Gesetze mit Qdrant
- **Comprehensive Analysis**: Verfassungs-, EU-Rechts-, Kollisions- und Sprachprüfung

## 🏗️ Architektur

### Multi-Agent System (`mas_legislative/`)
- **Planner Agent**: Koordiniert die Analyse-Pipeline
- **Constitution EU Verifier**: Prüft Verfassungs- und EU-Rechtskonformität
- **Collision Detector**: Erkennt Normenkollisionen
- **Delegation Checker**: Überprüft Delegationsnormen
- **Temporal Agent**: Analysiert zeitliche Aspekte
- **Structure Agent**: Bewertet strukturelle Qualität
- **Language Reviewer**: Prüft sprachliche Qualität
- **Explainer Agent**: Generiert finale Berichte

### German Laws Scraper (`BG_scrapper/`)
- **Optimized Processing**: 10x schnellere Verarbeitung
- **Intelligent Chunking**: Kontext-bewusste Textaufteilung
- **Law Name Extraction**: Automatische Extraktion von Gesetzesnamen
- **Hybrid Vector Storage**: Dense + Sparse Vektoren in Qdrant

## ��️ Installation

```bash
# Repository klonen
git clone https://github.com/KarstenSchnappauf/MAT.git
cd MAT

# Virtual Environment erstellen
python -m venv venv
source venv/bin/activate  # Linux/Mac
# oder
venv\Scripts\activate     # Windows

# Dependencies installieren
pip install -r requirements.txt

# Environment konfigurieren
cp .env.example .env
# OPENAI_API_KEY in .env eintragen
```

## ⚙️ Konfiguration

### Qdrant Setup
```bash
# Qdrant starten (Docker)
docker run -p 6333:6333 qdrant/qdrant

# Collection erstellen (wird automatisch durch BG_scrapper erstellt)
python BG_scrapper/bg_scrapper_optimized.py
```

### Environment Variables
```bash
OPENAI_API_KEY=your_openai_api_key_here
QDRANT_HOST=localhost
QDRANT_PORT=6333
```

## 📖 Verwendung

### Legislative Analyse
```bash
# Gesetzentwurf analysieren
python mas_legislative/main.py "path/to/gesetzentwurf.pdf" -o report.md
```

### German Laws Scraping
```bash
# Deutsche Gesetze verarbeiten
python BG_scrapper/bg_scrapper_optimized.py
```

## 📊 Technologie-Stack

- **LangChain/LangGraph**: Multi-Agent Orchestrierung
- **OpenAI GPT-4**: LLM für Analyse
- **Qdrant**: Vector Database mit Hybrid Search
- **Sentence Transformers**: Embedding-Generierung
- **TF-IDF**: Sparse Vector Generation
- **PDF Plumber**: PDF Text-Extraktion

## 👨‍💻 Autor

Karsten Schnappauf