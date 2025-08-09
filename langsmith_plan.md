Plan (einfach starten, modular erweitern)

Phase 1 – Basistracing ohne Codeänderungen
Installieren:
mas_legislative/requirements_mat.txt um langsmith>=0.1.0,<0.3.0 erweitern (in Conda-Env mat installieren) 1.
.env ergänzen:
LANGCHAIN_TRACING_V2=true
LANGCHAIN_ENDPOINT=https://api.smith.langchain.com
LANGCHAIN_API_KEY=...
Optional: LANGCHAIN_PROJECT=mas_legislative
Wirkung: Alle langchain_openai-Aufrufe (inkl. O3) werden automatisch vollständig getraced – sofort bessere Traceability/Explainability, inkl. Prompts, Outputs, Token, Latenz.

Phase 2 – Kritische Funktionen gezielt annotieren (Explainability + Kontext)
Ziel: Parent-Runs mit reichhaltigen Metadaten und klarer Hierarchie.
Vorgehen: @traceable auf zentrale Entry-Points und Agent-Schritte:
main.py: Um den Workflow-Run (Input-PDF, Prompt, Output-Pfade, Findings).
agents/planner_agent.py: Planungs-Schritt mit O3 (Plan-Kontext, Constraints).
agents/collision_detector.py, agents/delegation_checker.py: O3-Reasoning-Schritte (Kollisions-/Art.80-Logik).
agents/explainer.py, structure_agent.py, language_reviewer.py, temporal_agent.py, constitution_eu_verifier.py: Kernfunktion je Agent.
Beispiel:
final_state
planning_json
Metadaten-Standards:
Auf Workflow-Ebene: pdf_path, custom_prompt, output_report, num_findings, qdrant_host, qdrant_collection.
Auf Agent-Ebene: agent_name, risk_level (falls vorhanden), retrieval_top_k, doc_sources.

Phase 3 – Direkte OpenAI-Nutzung konsolidieren (Lücken im Tracing schließen)
Bevorzugt: tools/retrieval.py von openai.OpenAI(...).embeddings.create(...) auf langchain_openai.OpenAIEmbeddings umstellen (identisch zu tools/faiss_pdf_store.py). Dann ist alles automatisch getraced.
Alternativ (falls Beibehaltung erforderlich): OpenAI-Client wrappen.
)
Ergebnis: Keine „blinden“ Calls mehr, durchgehende Tracebility.

Phase 4 – Evaluation: Datasets, automatische Tests, Regressionen
Dataset in LangSmith: Inputs (PDF-Pfad + optionaler Prompt), Erwartungsfelder (z. B. strukturierte Findings, Risikoeinstufung).
Evaluatoren:
Heuristik: JSON-Validität, Pflichtfelder vorhanden, Anzahl Findings > 0.
LLM-basiert: „Relevance“, „Groundedness“ (anhand Qdrant-Snippets), „Conciseness/Clarity“.
Pairwise: O3 vs. GPT-4o Varianten zur Qualitätsauswahl.
Script mas_legislative/tools/evaluate_langsmith.py:
Läuft run_on_dataset(project="mas_legislative", dataset="...")
Registriert Evaluatoren, schreibt Ergebnisse/Regression-Zusammenfassung ins Terminal und optional Markdown in reports/ 2.
CI/Regressions-Check: Schwellen (z. B. min. Pass-Rate, max. Fehlerquote) vor Merge/Release.

Phase 5 – Monitoring, Privacy, Bedienung (UX)
Monitoring:
Tags/Metadaten oben nutzen → gefilterte Dashboards (pro Agent, pro Modell, pro Rechtsgebiet).
Optional Sampling in Produktion, sensible Inhalte anonymisieren (z. B. PDF-Dateiname ohne personenbezogene Daten).
CLI-UX:
Optional Flags in main.py: --ls-enable/--ls-project (überschreiben .env), Statusausgabe mit Link zum Run (falls verfügbar).
Reports:
In reports/*.md optional Abschnitt „Tracing & Evaluation“ mit kurzer Metrik-Zusammenfassung und Hinweis auf LangSmith-Dashboard.