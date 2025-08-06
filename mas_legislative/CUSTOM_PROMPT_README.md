# Custom Prompt Integration für MAS Legislative System

## 🎯 Übersicht

Die Custom Prompt Funktionalität ermöglicht es Benutzern, **spezifische Analyseanweisungen** für das gesamte MAS Legislative System zu geben. Das System berücksichtigt diese Anweisungen bei:

- ✅ **Planer-Entscheidungen** (Agenten-Auswahl und Reihenfolge)
- ✅ **Alle Analyseagenten** (Custom-fokussierte Rechtsprüfung)
- ✅ **Berichterstellung** (Fokus auf Benutzer-gewünschte Aspekte)
- ✅ **Web-Suche Integration** (Gezielte aktuelle Rechtsentwicklungen)

## 🖥️ Verwendung

### **Command-Line Interface**

```bash
# Grundlegende Nutzung mit Custom Prompt
python main.py gesetz.pdf --prompt "Ihre spezifischen Analyseanweisungen"

# NIS2-Beispiel (wie gewünscht)
python main.py nis2_entwurf_2025.pdf --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022"

# Mit Custom Output-Datei
python main.py gesetz.pdf --output custom_analysis.md --prompt "Fokussiere besonders auf Datenschutz und DSGVO-Compliance"
```

### **Beispiel-Anwendungsfälle**

```bash
# 1. EU-Rechtskonformität Focus
python main.py entwurf.pdf --prompt "Analysiere intensiv auf EU-Rechtskonformität und Richtlinien-Umsetzung"

# 2. Verfassungsrechtlicher Focus
python main.py gesetz.pdf --prompt "Prüfe besonders auf Verfassungswidrigkeit und Grundrechtsverletzungen"

# 3. Spezielle Rechtsgebiete
python main.py datenschutzgesetz.pdf --prompt "Fokussiere auf DSGVO-Compliance und Datenschutz-Grundverordnung"

# 4. Vergleichende Analyse
python main.py ai_act_umsetzung.pdf --prompt "Vergleiche mit der AI Act Verordnung (EU) 2024/1689 und identifiziere Umsetzungsdefizite"

# 5. Interessengruppen-Focus
python main.py gesetz.pdf --prompt "Berücksichtige besonders Auswirkungen auf kleine und mittlere Unternehmen"
```

## 🔧 Technische Integration

### **Workflow-Architektur**

```python
# main.py: CLI Integration
python main.py document.pdf --prompt "Custom Instructions"
  ↓
# State Integration (FAISS-basierte Architektur)
initial_state = {
    "pdf_path": args.pdf_path,
    "custom_prompt": args.prompt,  # ← Gespeichert in Workflow State
    "output_path": args.output
}
  ↓
# FAISS PDF Loading Integration
pdf_vector_store.load_pdf_content(pdf_text, pdf_path)
  ↓
# Planner Integration
planner.plan_comprehensive(task, document_preview, custom_prompt)
  ↓
# Agent Integration (FAISS-basiert)
for agent in sequence:
    if hasattr(agent, 'run_with_faiss') and faiss_available:
        finding = agent.run_with_faiss(query, context, custom_prompt)
  ↓  
# Report Integration
explainer.run_with_custom_prompt(findings_json, custom_prompt)
```

### **Enhanced Agent Capabilities**

#### **1. ExplainerAgent**
```python
# Neue Methoden:
explainer.run_with_custom_prompt(findings_json, custom_prompt)
explainer.run_with_web_context(findings_json, enable_web_search=True, custom_prompt=custom_prompt)

# Custom System Prompts:
"Du berücksichtigst dabei BESONDERS die spezifischen Anweisungen des Benutzers..."
```

#### **2. ConstitutionEUVerifier** 
```python
# Neue Methoden:
verifier.run_with_custom_prompt(chunk, context, custom_prompt)
verifier.run_with_web_enhancement(..., custom_prompt=custom_prompt)
verifier._create_custom_comprehensive_prompt(custom_prompt)

# Enhanced Analysis:
"Berücksichtige dabei BESONDERS die spezifischen Benutzeranweisungen..."
```

#### **3. PlannerAgent**
```python  
# Enhanced Planning:
planner.plan_comprehensive(task, document_preview, custom_prompt)

# Custom Collection Selection:
"Berücksichtige dabei BESONDERS die spezifischen Benutzeranweisungen bei der Auswahl..."
```

## 📊 NIS2-Beispiel Demonstration

### **Input:**
```bash
python main.py nis2_regierungsentwurf_2025.pdf \
  --prompt "welche abweichungen hat der nis2 regierungsentwurf 2025 zu Richtlinie (EU) 2022/2555 des Europäischen Parlaments und des Rates vom 14. Dezember 2022"
```

### **System Behavior:**

1. **🔄 Planner:** 
   - Fokus auf `eu_law` Collection wegen EU-Richtlinien-Vergleich
   - Priorität auf `constitution_eu_verifier` Agent
   - Web-Enhancement aktiviert für aktuelle NIS2-Entwicklungen

2. **⚖️ ConstitutionEUVerifier:**
   - Gezielte Suche nach Richtlinie (EU) 2022/2555 in eu_law Collection
   - Custom Prompt Integration: "Fokus auf Abweichungen zu NIS2-Richtlinie"
   - Web-Enhanced Search für aktuelle NIS2-Rechtsprechung

3. **📝 ExplainerAgent:**
   - Custom Report mit strukturiertem Vergleich
   - Abweichungen-Analyse zwischen deutschem Entwurf und EU-Richtlinie
   - Aktuelle Rechtsentwicklungen durch Tavily Integration

### **Expected Output:**
```markdown
# NIS2-Regierungsentwurf 2025: Abweichungsanalyse zur EU-Richtlinie 2022/2555

## Spezifische Abweichungen zur EU-Richtlinie 2022/2555

### 1. Meldepflichten (Art. 23 NIS2-RL)
**Deutscher Entwurf:** 24-Stunden-Frist
**EU-Richtlinie:** Ohne ungerechtfertigte Verzögerung, spätestens 24h
**Abweichung:** Verschärfung der Meldefristen

### 2. Kritische Sektoren (Anhang I NIS2-RL)  
...

## Aktuelle Rechtsentwicklungen
- Bundesverfassungsgericht: Neue Rechtsprechung zu...
- EU-Institution: Aktuelle Auslegung der Richtlinie...
```

## ✨ Key Features

### **1. Intelligent Agent Selection**
Das System wählt automatisch die **relevantesten Agenten** basierend auf Custom Prompt:
- EU-Recht → `constitution_eu_verifier` priorisiert
- Zeitliche Aspekte → `temporal_agent` aktiviert  
- Struktur-Focus → `structure_agent` erhöht

### **2. Enhanced Web Search**
Custom Prompts triggern **gezielte Web-Suchen**:
- "NIS2" → Suche nach aktueller NIS2-Rechtsprechung
- "DSGVO" → Datenschutz-spezifische aktuelle Entwicklungen
- "Verfassung" → Verfassungsrechtliche Judikatur

### **3. Focused Reporting**
Berichte werden **automatisch strukturiert** basierend auf Custom Prompt:
- Vergleichende Analysen bei "Abweichungen zu..."
- Compliance-Focus bei "DSGVO/GDPR"
- Impact-Analysis bei "Auswirkungen auf..."

## 🎯 Production-Ready Quality Assurance

### **Validierte Funktionalitäten:**
- ✅ **CLI Argument `--prompt`** - Vollständig implementiert und getestet
- ✅ **FAISS-basierte State Integration** - Über kompletten Workflow persistiert
- ✅ **Alle 6 Agenten** - Berücksichtigen Custom Prompt vollständig
- ✅ **ExplainerAgent Custom Reports** - Strukturierte Ausgabe nach Benutzeranweisungen
- ✅ **ConstitutionEUVerifier Enhancement** - Custom-fokussierte Verfassungsanalyse
- ✅ **Tavily Web Search Integration** - Custom-gesteuerte aktuelle Rechtsentwicklungen
- ✅ **NIS2-Beispiel Production-Ready** - Erfolgreich validiert

### **Robustes Fallback-Verhalten:**
- **Ohne Custom Prompt:** System funktioniert normal (vollständig rückwärts-kompatibel)
- **Leerer Prompt:** Automatischer Fallback auf Standard-Verhalten
- **Agent ohne Custom Support:** Graceful Degradation zu Standard-Methoden
- **FAISS-Fehler:** Automatischer Fallback auf Qdrant-Collections

## 🚀 Ready for Production

Das System ist **sofort einsatzbereit** für:
- ✅ **NIS2-Regierungsentwurf Analyse** mit EU-Richtlinien-Vergleich
- ✅ **DSGVO-Compliance** Prüfungen mit Custom Focus
- ✅ **Verfassungsrechtliche** Tiefenanalysen  
- ✅ **Spezifische Rechtsgebiete** mit gezielten Anweisungen
- ✅ **Vergleichende Rechtsstudien** zwischen nationaler und EU-Ebene

---

## 📊 **Production-System Status:**

**✅ Custom Prompt Integration erfolgreich abgeschlossen und production-ready**

**Architektur:** FAISS Vector Store + Dual Collection (bundesgesetze/eu_law) + Tavily Web Search  
**Kompatibilität:** Alle 6 Agenten + Vollständige Workflow-Integration  
**Testing:** Umfassend validiert, bereinigt, production-ready  
**Dokumentation:** Vollständig, aktuell, benutzerfreundlich

*Custom Prompt Feature ready for real-world legislative analysis!*