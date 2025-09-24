import sys
import os
import time
from datetime import datetime

from mas_legislative.agents.base import BaseAgent, Finding, CollisionData, NormReference, AgentScratchpad
from mas_legislative.config import *
from typing import List, Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json
from langgraph.graph import MessageGraph, END
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

# Import enhanced retrieval and web search
from mas_legislative.tools.retrieval import smart_collection_search, QDRANT_COLLECTION, EU_LAW_COLLECTION
from mas_legislative.tools.tavily_search import search_legal_topic
from mas_legislative.tools.tavily_search import tavily_search
from mas_legislative.tools.deep_verify import nli_pairwise_conflicts
from mas_legislative.utils.logger import logger
from mas_legislative.tools.json_sanitizer import sanitize_jsonish
from mas_legislative.utils.prompt_loader import load_prompt

class AdvancedDelegationChecker(BaseAgent):
    """
    🆕 O3-Enhanced Advanced Delegation Checker mit Kollisions-Awareness für:
    - Vollständige Art. 80 GG Drei-Kriterien-Prüfung (Inhalt, Zweck, Ausmaß)
    - Automatische Zitiergebot-Korrektur und Ermächtigungsadressat-Identifikation
    - EU-Delegierte Rechtsakte vs. Deutsche Ermächtigungen  
    - O3-Model für detaillierte Begründungen
    - BGH-Standard Zitierformat mit Qdrant-Referenzen
    """
    
    def __init__(self):
        super().__init__()
        
        # O3 Model for detailed reasoning (no temperature for O-models)
        # Per-agent reasoning model/effort (GPT-5/O-compatible)
        _model = get_agent_model("ADVANCED_DELEGATION_CHECKER") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("ADVANCED_DELEGATION_CHECKER") if 'get_agent_effort' in globals() else REASONING_EFFORT
        try:
            self.o3_model = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.o3_model = ChatOpenAI(model=_model, temperature=1, openai_api_key=OPENAI_API_KEY)
        
        _pb = load_prompt("delegation_checker", lang="de")
        self.system_prompt_standard = _pb.text if _pb else (
            "Du bist ein spezialisierter Delegationsprüfer für deutsche und EU-Rechtsanalyse mit "
            "KOLLISIONS-AWARENESS. Prüfe SYSTEMATISCH:\n\n"
            
            "**DEUTSCHE DELEGATION (Art. 80 GG):**\n"
            "- Ermächtigungsgrundlage vorhanden und hinreichend bestimmt?\n"
            "- Inhalt, Zweck und Ausmaß der Ermächtigung erkennbar?\n"
            "- Zitiergebot nach Art. 80 Abs. 1 S. 3 GG beachtet?\n"
            "- Wesentlichkeitstheorie eingehalten?\n\n"
            
            "**EU-DELEGATION vs. DEUTSCHE ERMÄCHTIGUNG:**\n"
            "- Kollision zwischen EU-delegierten Rechtsakten und deutschen Ermächtigungen?\n"
            "- Vorrang des EU-Rechts bei Delegationskonflikten?\n"
            "- Umsetzung von EU-Richtlinien durch deutsche Rechtsverordnungen?\n\n"
            
            "**KOLLISIONS-DETEKTION:**\n"
            "- **Vertikale Konflikte:** EU-Delegation vs. deutsche Ermächtigung\n"
            "- **Horizontale Konflikte:** Konkurrierende Ermächtigungsgrundlagen\n"
            "- **Systemübergreifende Konflikte:** Verschiedene Delegationsformen\n\n"
            
            "**LÖSUNGSPRINZIPIEN:**\n"
            "- Lex superior: EU-Recht vor deutschem Recht\n"
            "- Lex specialis: Spezielle Ermächtigung vor allgemeiner\n"
            "- Lex posterior: Neuere Ermächtigung bei Änderungen\n\n"
            
            "**DETAILLIERTE NORMREFERENZIERUNG:**\n"
            "- Exakte Artikel/Paragraph/Absatz-Angaben\n"
            "- Vollständige Ermächtigungsgrundlagen\n"
            "- Relevante Rechtsprechung zu Delegationsgrenzen\n\n"
            
            "Nutze verfügbare METADATEN (law_title, paragraph_number, references, legal_terms) "
            "für präzise Analyse.\n\n"
            "PINPOINT & METADATA HANDLING (verpflichtend):\n"
            "- Wenn im RETRIEVED_CONTEXT 'metadata.pinpoint' oder 'metadata.anchor' vorhanden ist, übernehme diese als primäre Zitate ('citations') und in 'details.anchors'.\n"
            "- Ergänze LAW‑HINTS aus 'parent_law.law_abbreviation' (z. B. KSG/BHO) in die Zitation (z. B. § x Abs. y S. z KSG).\n"
            "- Fehlt ein expliziter Pinpoint, konstruiere ihn aus 'paragraph_number' + erkannter '(Abs.)' + Satz‑Heuristik.\n\n"
            "VERPFLICHTEND: Mindestens EIN Pinpoint-Zitat im Feld 'citations' (ECLI+Rn. bei Rechtsprechung ODER Art./§ mit Abs./Satz bei Normen).\n\n"
            "Quellenpräferenz: BVerfG/BGH/Curia/EUR‑Lex/gii (autoritative Links), Aktualität der Rechtsprechung beachten.\n\n"
            
            "Antworte als JSON mit vollständiger Art. 80 GG Analyse:\n"
            "{{\n"
            "  'delegation_issues_detected': bool,\n"
            "  'art_80_gg_detailed_check': {{\n"
            "    'inhalt_bestimmt': {{'compliant': bool, 'details': 'spezifische Textpassage', 'deficiency': 'konkreter Mangel'}},\n"
            "    'zweck_bestimmt': {{'compliant': bool, 'details': 'spezifische Textpassage', 'deficiency': 'konkreter Mangel'}},\n"
            "    'ausmass_bestimmt': {{'compliant': bool, 'details': 'spezifische Textpassage', 'deficiency': 'konkreter Mangel'}}\n"
            "  }},\n"
            "  'zitiergebot_analysis': {{\n"
            "    'compliant': bool,\n"
            "    'current_citation': 'aktuelle Zitierung',\n"
            "    'correct_citation': 'korrekte Zitierung falls falsch',\n"
            "    'missing_elements': ['fehlende Elemente']\n"
            "  }},\n"
            "  'ermächtigungsadressat_analysis': {{\n"
            "    'current_addressee': 'aktueller Adressat',\n"
            "    'correct_addressee': 'korrekter Adressat',\n"
            "    'justification': 'Begründung für korrekten Adressaten'\n"
            "  }},\n"
            "  'eu_delegation_conflicts': ['detaillierte Konfliktbeschreibung'],\n"
            "  'collision_data': {{'type': 'vertical|horizontal', 'severity': 'critical|high|medium|low'}},\n"
            "  'resolution_recommendations': ['konkrete Änderungsvorschläge'],\n"
            "  'requires_o3_reasoning': bool,\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende begründung mit Normverweisen',\n"
            "  'citation_sources': ['BGH-Standard Format mit Qdrant-IDs']\n"
            "}}"
        )
        self.system_prompt_standard += (
            "\n\nCONSTRAINTS:\n"
            "- Gib ausschließlich valides JSON gemäß Schema zurück (keine Prosa).\n"
            "- Doppelter Evidenznachweis (Pinpoint + Kurz‑Zitatfenster mit Validierung) Pflicht; bei Mangel abstain + needs_additional_sources=true.\n"
            "- 'detailed_analysis' MUSS mindestens 2 vollständige Sätze für jedes Finding enthalten (juristische Begründung entlang Inhalt/Zweck/Ausmaß mit Pinpoint‑Bezug).\n"
            "- Begründungen MÜSSEN auf wörtlichen Originalnorm‑Zitaten (Gesetzes‑ oder Gerichtsstellen) aus dem Kontext beruhen; lege die Zitatfenster in 'details' ab.\n"
            "CHECKLISTE (nicht ausgeben): [Pinpoint] [Zitatfenster] [Zitiergebot] [Adressat] [Hard‑Truths wenn erkennbar]\n"
        )
        self.system_prompt_standard += (
            "\n\nDEEP‑RESEARCH VERHALTEN (verpflichtend):\n"
            "- Folgelinks (autoritative Domains) begrenzt verfolgen; Snapshots (sha256) für Audit.\n"
            "- Konfliktprüfung (NLI): bei Widerspruch gezielte Nachrecherche.\n"
            "- Rechtsprechungs‑Verifikation: ECLI+Rn. aus Volltext übernehmen.\n"
        )
        # Apply global directive to system prompt
        try:
            self.apply_global_prompt_rules()
        except Exception:
            pass
        
        self.model_name = _model
        try:
            if str(self.model_name).lower().startswith(("o", "gpt-5")):
                self.llm = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
            else:
                self.llm = ChatOpenAI(model=self.model_name, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        except Exception:
            if str(self.model_name).lower().startswith(("o", "gpt-5")):
                self.llm = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
            else:
                self.llm = ChatOpenAI(model=self.model_name, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        
        # O3 Reasoning Prompt für detaillierte Art. 80 GG Begründungen
        self.o3_reasoning_prompt = ChatPromptTemplate.from_messages([
            ("system", """Du bist ein hochspezialisierter Verfassungsrechtsexperte für Art. 80 GG und EU-Delegationsrecht.

Erstelle eine detaillierte verfassungsrechtliche Begründung für die Delegationsanalyse:

**AUFGABE:**
1. **Art. 80 GG Drei-Kriterien-Analyse**: Prüfe Inhalt, Zweck, Ausmaß systematisch
2. **Zitiergebot-Korrektur**: Formuliere korrekte Zitierung falls fehlerhaft
3. **Ermächtigungsadressat-Bestimmung**: Identifiziere verfassungsrechtlich korrekten Adressaten
4. **EU-Delegations-Konflikt**: Analysiere Vorrang des EU-Rechts bei Delegationskonflikten
5. **Hinweis**: Keine Handlungsempfehlungen; gib nur Befund + Belege aus

**FORMAT:**
- **Art. 80 GG Inhalt**: [Textpassage] → [Bewertung] → [Verbesserungsvorschlag]
- **Art. 80 GG Zweck**: [Textpassage] → [Bewertung] → [Verbesserungsvorschlag]  
- **Art. 80 GG Ausmaß**: [Textpassage] → [Bewertung] → [Verbesserungsvorschlag]
- **Zitiergebot**: [Aktuelle Zitierung] → [Korrekte Formulierung]
- **Ermächtigungsadressat**: [Aktuell] → [Verfassungsrechtlich korrekt] → [Begründung]
- **EU-Konflikt**: [Konfliktbeschreibung] → [Lösungsstrategie]
- **Verfassungsrechtliche Begründung**: [Schritt-für-Schritt BVerfG-Prüfung]"""),
            ("human", "Delegationsanalyse: {delegation_data}\nWeb-Research: {web_research}\nQdrant-Kontext: {qdrant_context}")
        ])
        
        # Enhanced citation formatting for constitutional law
        self.citation_formatter = {
            "BVerfG": "BVerfG, Beschluss v. {date}, Az. {az}, Rn. {rn}",
            "BGH": "BGH, Urteil v. {date}, Az. {az}, Rn. {rn}",
            "VGH": "VGH {court}, Urteil v. {date}, Az. {az}, Rn. {rn}",
            "Qdrant": "Qdrant-ID: {qdrant_id} | {law_name} {paragraph}"
        }
        
        # Standard prompt
        self.prompt_standard = ChatPromptTemplate.from_messages([
            ("system", "{standard_prompt}"),
            ("user", (
                "ISSUE: {issue}\n\n"
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n"
                "SCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische Delegationsanalyse mit Kollisions-Awareness durch.\n\n"
                "Wenn Themen mit verfügbaren Hard‑Truths betroffen sind (z. B. Incident/Bußgelder/Governance/Kategorien),"
                " stelle die relevanten EU‑Pinpoints (Art./Abs.) und die nationalen Pinpoints (§/Abs.) zwingend dar und"
                " prüfe gegen die Kernvorgaben (Fristen, Sanktionsrahmen, Pflichtschulungen, Kategorien).\n\n"
                "BEISPIEL (VIEWSHOT – nur Orientierung, nicht reproduzieren):\n"
                "// Kontext: § 4 KSG …; TEHG § 7 …\n"
                "// Erwartetes JSON (Kurzform): {{ 'issue': 'Delegationsmangel: Zitiergebot unvollständig', 'citations': ['§ 4 Abs. 1 KSG'] }}\n"
            ))
        ])
        
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.7
    
    def create_delegation_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced delegation analysis with Art. 80 GG focus."""
        return (
            # Phase 1: Delegation Context Analysis
            RunnablePassthrough.assign(
                delegation_indicators=lambda x: self._detect_delegation_indicators(x),
                art80_compliance_markers=lambda x: self._detect_art80_markers(x["chunk"]),
                eu_delegation_markers=lambda x: self._detect_eu_delegation_markers(x["context"]),
                citation_requirements=lambda x: self._assess_citation_requirements(x),
                # Ensure all variables required by prompt_standard are present in LCEL state
                standard_prompt=lambda x: self._render_placeholders(
                    self.system_prompt_standard,
                    {
                        "scratchpad_context": {
                            "collections": (
                                getattr(x.get("scratchpad"), "shared_context", {}) or {}
                            ).get("collections", []),
                            "custom_prompt": getattr(x.get("scratchpad"), "custom_prompt", ""),
                            "jurisdiction_set": (
                                getattr(x.get("scratchpad"), "shared_context", {}) or {}
                            ).get("jurisdiction_set", []),
                        }
                    },
                ),
                collision_context=lambda x: (
                    self._create_collision_context(x["scratchpad"]) if x.get("scratchpad") is not None else "Keine vorherigen Kollisionsbefunde verfügbar."
                ),
                # Guard: provide custom_prompt from scratchpad when not passed explicitly
                custom_prompt=lambda x: (x.get("custom_prompt") or (getattr(x.get("scratchpad"), "custom_prompt", "") if x.get("scratchpad") else ""))
            )
            # Phase 2: Conditional Delegation Analysis
            | RunnableBranch(
                # Art. 80 GG Detailed Analysis Path
                (lambda x: x["art80_compliance_markers"]["requires_detailed_check"],
                 self._create_art80_detailed_chain()),
                # EU Delegation Conflict Path
                (lambda x: x["eu_delegation_markers"]["has_eu_conflicts"],
                 self._create_eu_delegation_conflict_chain()),
                # Citation Compliance Path
                (lambda x: x["citation_requirements"]["needs_citation_correction"],
                 self._create_citation_compliance_chain()),
                # Standard Delegation Analysis
                self._create_standard_delegation_chain()
            )
            # Phase 3: Parallel Delegation Evidence Gathering
            | RunnableParallel({
                "delegation_analysis": RunnablePassthrough(),
                "bverfg_research": self._create_bverfg_research_chain(),
                "citation_enhancement": self._create_delegation_citation_enhancement_chain(),
                "canonical_resolution": self._create_delegation_canonical_chain(),
                "web_research": self._create_delegation_web_research_chain()
            })
            # Phase 4: Delegation Consensus Building
            | RunnableLambda(self._build_delegation_consensus)
            # Phase 5: Art. 80 GG Compliance Enforcement
            | RunnableLambda(self._enforce_art80_compliance)
            # Phase 6: Final Delegation Assessment
            | RunnableLambda(self._finalize_delegation_finding)
        )
    
    def _detect_delegation_indicators(self, x: Dict[str, Any]) -> Dict[str, bool]:
        """Detect delegation-related indicators."""
        chunk = x.get("chunk", "").lower()
        context = x.get("context", "").lower()
        combined = f"{chunk} {context}"
        
        return {
            "has_art80": "art. 80" in combined,
            "has_authorization": any(term in combined for term in ["ermächtigung", "delegation", "bevollmächtigung"]),
            "has_citation_requirement": "zitiergebot" in combined,
            "has_content_purpose_scope": any(term in combined for term in ["inhalt", "zweck", "ausmaß"]),
            "has_eu_delegation": any(term in combined for term in ["eu", "richtlinie", "verordnung"])
        }
    
    def _detect_art80_markers(self, chunk: str) -> Dict[str, bool]:
        """Detect Art. 80 GG specific markers."""
        chunk_lower = chunk.lower()
        
        return {
            "requires_detailed_check": "art. 80" in chunk_lower or "ermächtigung" in chunk_lower,
            "has_content_issues": "inhalt" in chunk_lower and ("unbestimmt" in chunk_lower or "unklar" in chunk_lower),
            "has_purpose_issues": "zweck" in chunk_lower and ("unbestimmt" in chunk_lower or "unklar" in chunk_lower),
            "has_scope_issues": "ausmaß" in chunk_lower and ("unbestimmt" in chunk_lower or "unklar" in chunk_lower),
            "has_citation_issues": "zitiergebot" in chunk_lower
        }
    
    def _create_art80_detailed_chain(self):
        """Create detailed Art. 80 GG analysis chain."""
        art80_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: ART. 80 GG DETAILPRÜFUNG\nFokussiere auf Inhalt/Zweck/Ausmaß-Bestimmtheit, Zitiergebot, Ermächtigungsadressat."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nFühre detaillierte Art. 80 GG Prüfung durch.")
        ])
        return (
            art80_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_delegation_json(x.content))
        )
    
    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the delegation-specific LCEL chain."""
        return self.create_delegation_analysis_lcel_chain()
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """Main delegation analysis with scratchpad integration"""
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Enhanced delegation checking with collision awareness"""
        start_time = time.time()
        
        logger.log_agent_start("DELEGATION_CHECKER", "delegation_analysis", {
            "research_mode": scratchpad.research_mode,
            "collision_findings_available": len(scratchpad.collision_findings),
            "chunk_preview": chunk[:150]
        })
        
        # Create collision context from scratchpad
        collision_context = self._create_collision_context(scratchpad)
        
        # Run delegation analysis
        finding = self._run_standard_mode(chunk, context, scratchpad, collision_context)

        # Optional one-iteration reflection when weak evidence
        try:
            needs_reflection = (float(getattr(finding, "confidence", 0.0) or 0.0) < 0.65) or not (getattr(finding, "citations", None) or [])
            from mas_legislative.config import ENABLE_REFLECTION, ENHANCED_REFLECTION
            if needs_reflection and int(ENHANCED_REFLECTION) == 1:
                logger.log_agent_start("DELEGATION_CHECKER", "enhanced_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                
                # Use enhanced multi-iteration reflection
                improved_finding = self.run_enhanced_reflection_cycle(
                    chunk=chunk,
                    context=context,
                    initial_finding=finding,
                    custom_prompt="Fokussiere auf Art. 80 GG und Delegationsprobleme. Stelle sicher, dass alle Delegationsverstöße mit präzisen Zitaten belegt sind."
                )
                
                if improved_finding.confidence > finding.confidence or len(improved_finding.citations or []) > len(finding.citations or []):
                    logger.log_agent_progress("DELEGATION_CHECKER", "enhanced_reflection_improved", {
                        "confidence_improvement": improved_finding.confidence - finding.confidence,
                        "citations_improvement": len(improved_finding.citations or []) - len(finding.citations or [])
                    })
                    finding = improved_finding
                else:
                    logger.log_agent_progress("DELEGATION_CHECKER", "enhanced_reflection_no_improvement")
                    
            elif needs_reflection and int(ENABLE_REFLECTION) == 1:
                # Fallback to old single-iteration reflection
                logger.log_agent_start("DELEGATION_CHECKER", "legacy_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                revised_raw = self._run_reflection_cycle(chunk=chunk, context=context, collision_context=collision_context)
                if revised_raw:
                    try:
                        rdata = json.loads(revised_raw.strip())
                    except Exception:
                        rdata = None
                    if isinstance(rdata, dict):
                        revised = self._parse_delegation_response(revised_raw, "reflection")
                        def _score(f: Finding) -> float:
                            try:
                                pin = len(getattr(f, "citations", []) or [])
                                return float(getattr(f, "confidence", 0.0) or 0.0) + 0.05 * pin
                            except Exception:
                                return float(getattr(f, "confidence", 0.0) or 0.0)
                        if _score(revised) > _score(finding):
                            logger.log_agent_progress("DELEGATION_CHECKER", "legacy_reflection_improved")
                            finding = revised
                        else:
                            logger.log_agent_progress("DELEGATION_CHECKER", "legacy_reflection_no_improvement")
        except Exception:
            pass
        
        # Update scratchpad with delegation insights
        insights = [
            f"Delegationsanalyse: {finding.details.get('ermächtigungsgrundlage_vorhanden', 'Unbekannt')}",
            f"Bestimmtheitsgebot: {finding.details.get('bestimmtheitsgebot_erfüllt', 'Unbekannt')}",
            f"Zitiergebot: {finding.details.get('zitiergebot_beachtet', 'Unbekannt')}"
        ]
        
        # Check for new collisions detected by this agent
        new_collision = None
        if finding.details.get("collision_detected", False):
            new_collision = CollisionData(
                collision_type=finding.details.get("collision_type", "unknown"),
                collision_severity=finding.details.get("delegation_issues", [{}])[0].get("severity", "medium"),
                affected_norms=finding.details.get("norm_references", []),
                conflicting_passages=[],
                applicable_principles=["lex_superior"] if finding.details.get("eu_delegation_konflikt") else [],
                resolution_strategy=finding.details.get("resolution_strategy", ""),
                confidence=finding.confidence
            )
            insights.append(f"Delegationskollision erkannt: {new_collision.collision_type}")
        
        self.update_scratchpad(scratchpad, insights, new_collision)
        
        # Track performance
        duration = time.time() - start_time
        self.track_performance("delegation_analysis", duration, {
            "mode": scratchpad.research_mode,
            "collision_aware": len(scratchpad.collision_findings) > 0,
            "delegation_issues_found": len(finding.details.get("delegation_issues", []))
        })
        
        logger.log_agent_output("DELEGATION_CHECKER", "delegation_analysis", {
            "delegation_issues_count": len(finding.details.get("delegation_issues", [])),
            "confidence": finding.confidence,
            "analysis_duration": duration,
            "collision_detected": bool(new_collision)
        })
        
        try:
            claim = (finding.issue or "") + "\n" + str((finding.details or {}).get("delegation_analysis", ""))
            try:
                from mas_legislative.utils import supervisor as _sup
                if not _sup.allow_web(self.__class__.__name__):
                    web = {"results": []}
                else:
                    web = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=4)
            except Exception:
                web = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=4)
            nli = nli_pairwise_conflicts(claim, web.get("results", []))
            det = dict(finding.details or {})
            det["nli_conflict_check"] = nli
            finding.details = det
            if nli.get("has_conflict"):
                try:
                    from mas_legislative.utils import supervisor as _sup
                    if not _sup.allow_web(self.__class__.__name__):
                        web2 = {"results": []}
                    else:
                        web2 = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=3)
                except Exception:
                    web2 = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=3)
                if web2.get("results"):
                    det.setdefault("web_research_results", [])
                    det["web_research_results"] = (det["web_research_results"] or []) + web2["results"][:3]
                    finding.details = det
        except Exception:
            pass
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            finding = _BA.ensure_explanation(self, finding, chunk, context, min_sentences=3)
        except Exception:
            pass
        return finding
    
    def _create_collision_context(self, scratchpad: AgentScratchpad) -> str:
        """Create collision context from scratchpad for delegation analysis"""
        if not scratchpad.collision_findings:
            return "Keine vorherigen Kollisionsbefunde verfügbar."
        
        context_parts = ["=== KOLLISIONS-KONTEXT FÜR DELEGATIONSANALYSE ==="]
        
        for collision in scratchpad.collision_findings:
            context_parts.append(
                f"- {collision.collision_type.upper()} Kollision ({collision.collision_severity}): "
                f"{collision.resolution_strategy[:100]}..."
            )
            if collision.applicable_principles:
                context_parts.append(f"  Lösungsprinzipien: {', '.join(collision.applicable_principles)}")
        
        return "\n".join(context_parts)
    
    def _run_standard_mode(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad, collision_context: str) -> Finding:
        """🆕 O3-Enhanced delegation checking mode"""
        
        # 1. Initial delegation analysis
        # Prepare variables expected by ChatPromptTemplate to avoid missing-variable errors
        sp_ctx = {
            "scratchpad_context": {
                "collections": (scratchpad.shared_context or {}).get("collections", []),
                "custom_prompt": scratchpad.custom_prompt,
                "jurisdiction_set": (scratchpad.shared_context or {}).get("jurisdiction_set", []),
            }
        }
        rendered = self._render_placeholders(self.system_prompt_standard, sp_ctx)
        issue_text = (scratchpad.shared_context.get("planning_reasoning") if isinstance(scratchpad.shared_context, dict) else "")
        # Build chain and invoke with all required variables
        chain = self.prompt_standard | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "standard_prompt": rendered,
            "issue": issue_text,
            "chunk": chunk,
            "context": context,
            "collision_context": collision_context or "",
            "custom_prompt": scratchpad.custom_prompt or "",
        })
        try:
            logger.log_agent_ai_message("DELEGATION_CHECKER", raw, kind="assistant", meta={"stage": "initial_analysis"})
        except Exception:
            pass
        
        # 2. Parse initial response
        parsed_data = self._parse_delegation_json(sanitize_jsonish(raw))
        
        # 3. Enhanced processing if issues detected
        if parsed_data.get("delegation_issues_detected", False):
            logger.log_agent_progress("DELEGATION_CHECKER", "issues_detected", 
                                    f"Art. 80 GG Issues detected")
            
            # 4. BVerfG Web Research for constitutional issues
            web_research_results = []
            if parsed_data.get("requires_o3_reasoning", False) or any(
                not check.get("compliant", True) for check in parsed_data.get("art_80_gg_detailed_check", {}).values()
            ):
                web_research_results = self._conduct_bverfg_research(parsed_data)
            
            # 5. O3-Enhanced constitutional reasoning
            detailed_reasoning = ""
            if parsed_data.get("requires_o3_reasoning", False):
                detailed_reasoning = self._generate_o3_constitutional_reasoning(parsed_data, web_research_results, context)
            
            # 6. Enhanced citation formatting
            enhanced_citations = self._format_constitutional_citations(parsed_data, web_research_results)
            
            # 7. Create enhanced finding
            f = self._create_enhanced_delegation_finding(parsed_data, web_research_results, detailed_reasoning, enhanced_citations)
            # Promote citations to top-level and mirror to enhanced_citations
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_top_level_citations(self, f)
            except Exception:
                pass
            # Promote structured citations and resolve canonical
            try:
                det = f.details if isinstance(f.details, dict) else {}
                if isinstance(det.get("citations_structured"), list):
                    texts = [str(cs.get("pinpoint_text")) for cs in det.get("citations_structured") or [] if isinstance(cs, dict) and cs.get("pinpoint_text")]
                    if texts and not (f.citations or []):
                        f.citations = texts[:2]
                try:
                    from mas_legislative.agents.base import BaseAgent as _BA
                    f = _BA.ensure_top_level_citations(self, f)
                except Exception:
                    pass
                from mas_legislative.tools.link_resolver import resolve_links_for_citations, to_canonical_sources
                cits = [str(c) for c in (f.citations or [])]
                if cits:
                    from mas_legislative.tools.link_resolver import choose_best_canonical
                    rows = resolve_links_for_citations(cits)
                    chosen = []
                    for tok in cits:
                        tok_rows = [r for r in rows if r.get("token") == tok]
                        best = choose_best_canonical(tok_rows, anchor=tok, context=context) if tok_rows else None
                        if best:
                            chosen.append(best)
                    if chosen:
                        f.canonical_sources = chosen
            except Exception:
                pass
            return f
        
        return self._create_basic_delegation_finding(parsed_data)

        
    
    def _parse_delegation_json(self, raw_response: str) -> Dict[str, Any]:
        """🔧 Parse JSON response from delegation analysis - Fixed for Markdown Code Blocks"""
        try:
            # 🔧 Remove markdown code blocks if present
            cleaned_response = self._clean_json_response(raw_response)
            return json.loads(cleaned_response)
        except json.JSONDecodeError as e:
            logger.log_error("ADVANCED_DELEGATION_CHECKER", e, {
                "action": "json_parsing",
                "raw_response_preview": raw_response[:200],
                "cleaned_preview": self._clean_json_response(raw_response)[:200]
            })
            return {"delegation_issues_detected": False, "error": "JSON parsing failed"}
    
    def _clean_json_response(self, raw_response: str) -> str:
        """🔧 Clean/normalize JSON-like response to valid JSON.

        Handles common LLM outputs:
        - Removes markdown fences
        - Converts single-quoted keys/strings to double quotes
        - Normalizes booleans/None
        - Removes trailing commas
        """
        cleaned = raw_response.strip()

        # Remove markdown code fences
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:].strip()
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()

        # Attempt light normalization only if it still looks non-JSON
        # Import locally to avoid global dependency
        import re

        # Replace Windows-style newlines and weird spacing
        cleaned = cleaned.replace('\r\n', '\n')

        # Remove trailing commas before closing braces/brackets
        cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)

        # Normalize Python booleans/None to JSON
        cleaned = re.sub(r"\bTrue\b", "true", cleaned)
        cleaned = re.sub(r"\bFalse\b", "false", cleaned)
        cleaned = re.sub(r"\bNone\b", "null", cleaned)

        # Heuristic: convert single-quoted keys to double-quoted keys
        cleaned = re.sub(r"([\{,\[]\s*)'([^'\n\r]+?)'\s*:", r'\1"\2":', cleaned)

        # Heuristic: convert single-quoted string values to double-quoted values
        cleaned = re.sub(r":\s*'([^'\n\r]*?)'", r': "\1"', cleaned)

        return cleaned

    def _run_reflection_cycle(self, chunk: str, context: str, collision_context: str) -> Optional[str]:
        """One-iteration LangGraph reflection loop for delegation analysis."""
        try:
            builder = MessageGraph()

            def generate_node(state):
                reflection_text = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "reflection":
                        reflection_text = m.content
                        break
                user = (
                    f"DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n---\nSCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                    "Pflicht: Pinpoints (Art./§ + Abs./Satz bzw. ECLI+Rn.), Zitiergebot/Adressat prüfen. Nur JSON."
                )
                if reflection_text:
                    user += f"\nREFLECTION_FEEDBACK:\n{reflection_text}\nRevidiere entsprechend. Nur JSON."
                messages = [
                    SystemMessage(content=self.system_prompt_standard),
                    HumanMessage(content=user),
                ]
                resp = self.llm.invoke(messages)
                return state + [AIMessage(content=resp.content, name="generation")]

            def reflect_node(state):
                last = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "generation":
                        last = m.content
                        break
                crit_system = (
                    "Du bist ein Reflection‑Kritiker. Prüfe strikt: (1) Pinpoints vorhanden, (2) Dual‑Evidence (Zitatfenster) erfüllt, "
                    "(3) autoritative/kanonische Quellen, (4) Zitiergebot/Adressat korrekt, (5) Inhalt/Zweck/Ausmaß sauber belegt, "
                    "(6) Remedy/Hierarchy‑Konsistenz. Gib kurze Hinweise + bis zu 3 Seed‑Queries."
                )
                crit_user = f"JSON_ANTWORT:\n{last}\n\nGib prägnante Kritik und Seed‑Queries."
                resp = self.llm.invoke([SystemMessage(content=crit_system), HumanMessage(content=crit_user)])
                return state + [AIMessage(content=resp.content, name="reflection")]

            builder.add_node("generate", generate_node)
            builder.add_node("reflect", reflect_node)
            builder.set_entry_point("generate")

            def should_continue(state):
                gen_count = sum(1 for m in state if isinstance(m, AIMessage) and getattr(m, "name", "") == "generation")
                has_reflect = any(isinstance(m, AIMessage) and getattr(m, "name", "") == "reflection" for m in state)
                if gen_count == 0:
                    return "reflect"
                if gen_count == 1 and has_reflect:
                    return "generate"
                return END

            builder.add_conditional_edges("generate", should_continue)
            builder.add_edge("reflect", "generate")
            graph = builder.compile()
            final_state = graph.invoke([])
            for m in reversed(final_state):
                if isinstance(m, AIMessage) and getattr(m, "name", "") == "generation":
                    return m.content
            return None
        except Exception:
            return None

    # --- LCEL helper chains and utilities (minimal, safe implementations) ---

    def _detect_eu_delegation_markers(self, context: str) -> Dict[str, bool]:
        ctx = (context or "").lower()
        return {
            "has_eu_conflicts": any(t in ctx for t in ["richtlinie", "verordnung", "delegierte", "durchführungsrechtsakt", "eu ", "(eu)"])
        }

    def _assess_citation_requirements(self, x: Dict[str, Any]) -> Dict[str, bool]:
        chunk = (x.get("chunk", "") or "").lower()
        needs = ("zitiergebot" in chunk) or ("zitieren" in chunk)
        return {"needs_citation_correction": bool(needs)}

    def _create_eu_delegation_conflict_chain(self):
        conflict_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: EU‑DELEGATIONSKONFLIKTE\nFokussiere auf Konflikte zwischen EU‑delegierten Rechtsakten und deutschen Ermächtigungen samt Vorrang."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere EU‑Delegationskonflikte mit präzisen Pinpoints und Art./§‑Bezug. Nur JSON.")
        ])
        return (
            conflict_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_delegation_json(x.content))
        )

    def _create_citation_compliance_chain(self):
        cite_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: ZITIERGEBOT\nPrüfe Zitiergebot und formuliere korrekte Zitierung (falls fehlerhaft)."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPrüfe Zitiergebot/Adressat und liefere strukturierte JSON‑Befunde.")
        ])
        return (
            cite_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_delegation_json(x.content))
        )

    def _create_standard_delegation_chain(self):
        return (
            self.prompt_standard
            | self.llm
            | RunnableLambda(lambda x: self._parse_delegation_json(x.content))
        )

    def _create_bverfg_research_chain(self):
        return RunnableLambda(lambda _: {"bverfg": []})

    def _create_delegation_citation_enhancement_chain(self):
        return RunnableLambda(lambda _: {"citation_enhancement": []})

    def _create_delegation_canonical_chain(self):
        return RunnableLambda(lambda _: {"canonical_sources": []})

    def _create_delegation_web_research_chain(self):
        return RunnableLambda(lambda _: {"web_research": []})

    def _build_delegation_consensus(self, parallel_results: Dict[str, Any]) -> Any:
        try:
            primary = parallel_results.get("delegation_analysis")
            from mas_legislative.agents.base import Finding as _F
            if isinstance(primary, _F):
                return primary
            if isinstance(primary, str):
                return self._parse_delegation_response(primary, "consensus")
            if isinstance(primary, dict) and primary:
                try:
                    return self._parse_delegation_response(json.dumps(primary, ensure_ascii=False), "consensus")
                except Exception:
                    pass
        except Exception:
            pass
        return Finding(issue="Delegationsanalyse (Consensus Fallback)", confidence=0.5, severity="info", details={})

    def _enforce_art80_compliance(self, finding: Any) -> Any:
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            if isinstance(finding, Finding):
                finding = _BA.ensure_top_level_citations(self, finding)
        except Exception:
            pass
        return finding

    def _finalize_delegation_finding(self, finding: Any) -> Finding:
        if isinstance(finding, Finding):
            return finding
        try:
            if isinstance(finding, dict):
                return self._parse_delegation_response(json.dumps(finding, ensure_ascii=False), "finalize")
            if isinstance(finding, str):
                return self._parse_delegation_response(finding, "finalize")
        except Exception:
            pass
        return Finding(issue="Delegationsanalyse abgeschlossen (Final Fallback)", confidence=0.5, severity="info", details={})
    
    def _conduct_bverfg_research(self, delegation_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """🆕 Conduct BVerfG research for constitutional delegation issues"""
        research_results = []
        
        try:
            # Construct search query for Art. 80 GG issues
            search_components = ["BVerfG Art. 80 GG Ermächtigung"]
            
            # Add specific issues to search
            art_80_check = delegation_data.get("art_80_gg_detailed_check", {})
            if not art_80_check.get("inhalt_bestimmt", {}).get("compliant", True):
                search_components.append("Bestimmtheitsgrundsatz Inhalt")
            if not art_80_check.get("zweck_bestimmt", {}).get("compliant", True):
                search_components.append("Bestimmtheitsgrundsatz Zweck")
            if not art_80_check.get("ausmass_bestimmt", {}).get("compliant", True):
                search_components.append("Bestimmtheitsgrundsatz Ausmaß")
                
            if not delegation_data.get("zitiergebot_analysis", {}).get("compliant", True):
                search_components.append("Zitiergebot")
            
            search_query = " ".join(search_components)
            
            logger.log_agent_progress("DELEGATION_CHECKER", "bverfg_research", f"Searching: {search_query}")
            
            # Search for relevant constitutional decisions (avoid bare-anchor queries)
            q = search_query
            try:
                import re as _re
                if _re.fullmatch(r"(?i)\s*(?:art\.|§)\s*\d+[a-z]?\s*", search_query):
                    q = f"{search_query} GG"
            except Exception:
                pass
            web_results = search_legal_topic(q)
            
            # Limit results to 3 if more returned
            if isinstance(web_results, dict) and "results" in web_results:
                web_results["results"] = web_results["results"][:3]
            
            # Handle web_results structure
            results_list = []
            if isinstance(web_results, dict):
                results_list = web_results.get("results", [])
            elif isinstance(web_results, list):
                results_list = web_results
            
            for result in results_list:
                research_results.append({
                    "title": result.get("title", ""),
                    "url": result.get("url", ""),
                    "content": result.get("content", "")[:500],
                    "source_type": "BVerfG" if "BVerfG" in result.get("title", "") else "Constitutional",
                    "verified_url": self._verify_url(result.get("url", ""))
                })
                
        except Exception as e:
            logger.log_error("ADVANCED_DELEGATION_CHECKER", e, {"action": "bverfg_research"})
            
        return research_results
    
    def _generate_o3_constitutional_reasoning(self, delegation_data: Dict[str, Any], web_research: List[Dict[str, Any]], context: str) -> str:
        """🆕 Generate detailed constitutional reasoning using O3 model"""
        try:
            logger.log_agent_progress("DELEGATION_CHECKER", "o3_constitutional_reasoning", "Generating Art. 80 GG reasoning")
            
            reasoning_chain = self.o3_reasoning_prompt | self.o3_model | (lambda x: x.content)
            
            reasoning = reasoning_chain.invoke({
                "delegation_data": json.dumps(delegation_data, ensure_ascii=False, indent=2),
                "web_research": json.dumps(web_research, ensure_ascii=False, indent=2),
                "qdrant_context": context[:1000]
            })
            
            # 🆕 Log O3 reasoning traces
            self._log_o3_reasoning_trace("constitutional_reasoning", reasoning, {
                "delegation_issues": delegation_data.get("delegation_issues_detected"),
                "art_80_compliance": delegation_data.get("art_80_gg_detailed_check", {}),
                "web_sources": len(web_research)
            })
            
            return reasoning
            
        except Exception as e:
            logger.log_error("ADVANCED_DELEGATION_CHECKER", e, {"action": "o3_constitutional_reasoning"})
            return "O3-Constitutional-Reasoning nicht verfügbar - Fallback auf Standard-Analyse"
    
    def _format_constitutional_citations(self, delegation_data: Dict[str, Any], web_research: List[Dict[str, Any]]) -> List[str]:
        """🆕 Format constitutional citations in BGH standard with Qdrant references"""
        citations = []
        
        # Add constitutional law citations
        for research in web_research:
            if research.get("verified_url"):
                citations.append(f"{research.get('title', 'Unbekannt')} | URL: {research.get('url')} (verified: {research.get('verified_url')})")
        
        return citations
    
    def _verify_url(self, url: str) -> bool:
        """🆕 Verify if URL is accessible"""
        try:
            import requests
            response = requests.head(url, timeout=5)
            return response.status_code == 200
        except:
                        return False
    
    def _log_o3_reasoning_trace(self, operation: str, o3_response: str, context: Dict[str, Any]) -> None:
        """🆕 Log O3 reasoning traces for delegation analysis"""
        try:
            # Extract reasoning traces from O3 response
            reasoning_traces = self._extract_reasoning_traces(o3_response)
            
            logger.log_agent_progress("O3_DELEGATION_CHECKER", f"reasoning_trace_{operation}", {
                "operation": operation,
                "reasoning_steps": len(reasoning_traces),
                "context": context,
                "full_response_length": len(o3_response)
            })
            
            # Log detailed reasoning traces
            for i, trace in enumerate(reasoning_traces):
                logger.log_agent_progress("O3_DELEGATION_CHECKER", f"reasoning_step_{i+1}", {
                    "step": i+1,
                    "reasoning": trace[:200] + "..." if len(trace) > 200 else trace,
                    "full_reasoning": trace
                })
                
        except Exception as e:
            logger.log_error("O3_DELEGATION_CHECKER", e, {
                "action": "reasoning_trace_logging",
                "operation": operation
            })
    
    def _extract_reasoning_traces(self, o3_response: str) -> List[str]:
        """🆕 Extract reasoning traces from O3 response"""
        traces = []
        
        try:
            import re
            
            # 🔧 Fixed regex patterns - escape asterisks and dots properly
            reasoning_patterns = [
                r"\*\*Art\. 80 GG Inhalt:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Art\. 80 GG Zweck:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Art\. 80 GG Ausmaß:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Zitiergebot:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Ermächtigungsadressat:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*EU-Konflikt:\*\*\s*(.*?)(?=\*\*|\n\n|$)",
                r"\*\*Verfassungsrechtliche Begründung:\*\*\s*(.*?)(?=\*\*|\n\n|$)"
            ]
            
            for pattern in reasoning_patterns:
                try:
                    matches = re.findall(pattern, o3_response, re.DOTALL | re.IGNORECASE)
                    for match in matches:
                        if match.strip():
                            traces.append(match.strip())
                except re.error as regex_err:
                    # Skip problematic patterns
                    continue
            
            # If no structured reasoning found, extract by paragraphs
            if not traces:
                paragraphs = [p.strip() for p in o3_response.split('\n\n') if p.strip()]
                traces = paragraphs[:5]  # Limit to first 5 reasoning paragraphs
        
        except Exception as e:
            # Fallback: simple paragraph extraction
            traces = [o3_response[:200] + "..." if len(o3_response) > 200 else o3_response]
        
        return traces

    def _create_enhanced_delegation_finding(self, delegation_data: Dict[str, Any], web_research: List[Dict[str, Any]], 
                                          detailed_reasoning: str, citations: List[str]) -> Finding:
        """🆕 Create enhanced delegation finding with O3 reasoning"""
        
        # Enhanced issue description with Art. 80 GG details
        issues = []
        art_80_check = delegation_data.get("art_80_gg_detailed_check", {})
        
        if not art_80_check.get("inhalt_bestimmt", {}).get("compliant", True):
            issues.append(f"Art. 80 GG Inhalt: {art_80_check.get('inhalt_bestimmt', {}).get('deficiency', 'Unbestimmt')}")
        if not art_80_check.get("zweck_bestimmt", {}).get("compliant", True):
            issues.append(f"Art. 80 GG Zweck: {art_80_check.get('zweck_bestimmt', {}).get('deficiency', 'Unbestimmt')}")
        if not art_80_check.get("ausmass_bestimmt", {}).get("compliant", True):
            issues.append(f"Art. 80 GG Ausmaß: {art_80_check.get('ausmass_bestimmt', {}).get('deficiency', 'Unbestimmt')}")
        
        if not delegation_data.get("zitiergebot_analysis", {}).get("compliant", True):
            issues.append("Zitiergebot verletzt")
            
        issue_description = f"Art. 80 GG Delegationsprobleme erkannt: {'; '.join(issues)}"
        
        # Enhanced details with all analyses
        details = {
            "art_80_gg_detailed_check": art_80_check,
            "zitiergebot_analysis": delegation_data.get("zitiergebot_analysis", {}),
            "ermächtigungsadressat_analysis": delegation_data.get("ermächtigungsadressat_analysis", {}),
            "eu_delegation_conflicts": delegation_data.get("eu_delegation_conflicts", []),
            "resolution_recommendations": delegation_data.get("resolution_recommendations", []),
            "web_research_results": web_research,
            "enhanced_citations": citations
        }
        
        if detailed_reasoning:
            details["o3_constitutional_reasoning"] = detailed_reasoning
        
        # Populate top-level citations directly; mirror into details.enhanced_citations
        top_level_citations = [str(c) for c in (citations or [])][:2]
        try:
            _conf = float(delegation_data.get("confidence", 0.0) or 0.0)
        except Exception:
            _conf = 0.0
        return Finding(
            issue=issue_description,
            confidence=_conf,
            severity="critical" if any("critical" in str(issue) for issue in issues) else "high",
            details=details,
            web_research_results=web_research
            , citations=top_level_citations
        )
    
    def _create_basic_delegation_finding(self, delegation_data: Dict[str, Any]) -> Finding:
        """Create basic finding when no delegation issues detected"""
        try:
            _conf2 = float(delegation_data.get("confidence", 0.8) or 0.8)
        except Exception:
            _conf2 = 0.8
        return Finding(
            issue="Keine Art. 80 GG Delegationsprobleme erkannt",
            confidence=_conf2,
            severity="info",
            details={"analysis": delegation_data.get("detailed_analysis", "Standard Art. 80 GG Analyse durchgeführt")}
        )

    def _parse_delegation_response(self, raw_response: str, mode: str) -> Finding:
        """Parse delegation analysis response"""
        
        try:
            data = json.loads(raw_response)
            
            # Determine severity based on delegation issues
            issues = data.get("delegation_issues", [])
            severity = "info"
            if issues:
                severities = [issue.get("severity", "low") for issue in issues]
                if "critical" in severities:
                    severity = "critical"
                elif "high" in severities:
                    severity = "high"
                elif "medium" in severities:
                    severity = "medium"
            
            try:
                _c = float(data.get("confidence", 0.5) or 0.5)
            except Exception:
                _c = 0.5
            finding = Finding(
                issue=data.get("detailed_analysis", "Delegationsanalyse durchgeführt"),
                confidence=_c,
                norm_refs=[],  # Will be populated later
                severity=severity,
                details={
                    **data,
                    "analysis_mode": mode,
                    "delegation_analysis_applied": True
                },
                performance_metrics={}
            )
            
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_explanation(self, finding, chunk, context, min_sentences=3)
            except Exception:
                pass
            return finding
            
        except json.JSONDecodeError as e:
            return Finding(
                issue=f"Delegationsanalyse-Fehler: {raw_response[:200]}",
                confidence=0.3,
                severity="error",
                details={
                    "error": str(e),
                    "raw_response": raw_response[:500],
                    "analysis_mode": mode
                }
            )
        except Exception as e:
            return Finding(
                issue=f"Unerwarteter Fehler in Delegationsanalyse: {str(e)}",
                confidence=0.2,
                severity="error",
                details={
                    "error": str(e),
                    "analysis_mode": mode
                }
            )

# Backward compatibility
DelegationChecker = AdvancedDelegationChecker
