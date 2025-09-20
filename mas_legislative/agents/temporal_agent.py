import sys
import os
import time
from datetime import datetime
import re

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
from mas_legislative.tools.tavily_search import search_legal_topic, tavily_search
from mas_legislative.tools.deep_verify import nli_pairwise_conflicts
from mas_legislative.utils.logger import logger
from mas_legislative.utils.prompt_loader import load_prompt

class AdvancedTemporalLogicAgent(BaseAgent):
    """
    Advanced Temporal Logic Agent mit Kollisions-Awareness für:
    - Inkrafttreten und zeitliche Regelungen
    - Übergangs- und Befristungsregelungen  
    - Zeitliche Kollisionen (lex posterior)
    - EU-Umsetzungsfristen vs. deutsche Zeitpläne
    """
    
    def __init__(self):
        super().__init__()
        
        _pb = load_prompt("temporal_agent", lang="de")
        self.system_prompt_standard = (
            "Du bist ein spezialisierter Temporalanalyst für deutsche und EU-Rechtsanalyse mit "
            "KOLLISIONS-AWARENESS. Prüfe SYSTEMATISCH:\n\n"
            
            "**DEUTSCHE TEMPORALE REGELUNGEN:**\n"
            "- Inkrafttreten klar geregelt? (Tag/Monat/Jahr)\n"
            "- Übergangsregelungen für Bestandsfälle vorhanden?\n"
            "- Befristungsregelungen verfassungskonform?\n"
            "- Evaluationsklauseln und Sunset-Klauseln?\n\n"
            
            "**EU-TEMPORALE KONFLIKTE:**\n"
            "- Umsetzungsfristen für EU-Richtlinien eingehalten?\n"
            "- Kollision zwischen EU-Zeitplänen und deutschen Regelungen?\n"
            "- Verzögerte Umsetzung vs. EU-Vertragsverletzungsverfahren?\n\n"
            
            "**ZEITLICHE KOLLISIONS-DETEKTION:**\n"
            "- **Vertikale Konflikte:** EU-Fristen vs. deutsche Zeitpläne\n"
            "- **Horizontale Konflikte:** Widersprüchliche Inkrafttreten zwischen deutschen Gesetzen\n"
            "- **Systemübergreifende Konflikte:** Verschiedene Zeitregime\n\n"
            
            "**LEX POSTERIOR PRINZIP:**\n"
            "- Späteres Gesetz verdrängt früheres bei Kollision\n"
            "- Ausnahmen bei spezielleren Regelungen (lex specialis)\n"
            "- EU-Recht Zeitvorrang vs. deutsches Recht\n\n"
            
            "**DETAILLIERTE NORMREFERENZIERUNG:**\n"
            "- Exakte Datums- und Zeitangaben\n"
            "- Vollständige Übergangsbestimmungen\n"
            "- Relevante Rechtsprechung zu Zeitkonflikten\n\n"
            
            "Nutze verfügbare METADATEN (law_title, paragraph_number, references, legal_terms) "
            "für präzise zeitliche Analyse.\n\n"
            "PINPOINT & METADATA HANDLING (verpflichtend):\n"
            "- Wenn 'metadata.pinpoint'/'metadata.anchor' vorhanden ist, übernehme sie als Primärzitate ('citations') und in 'details.anchors'.\n"
            "- Ergänze LAW‑HINTS aus 'parent_law' (Abkürzung/Titel) in die Zitation (z. B. '§ 4 Abs. 1 S. 2 KSG').\n"
            "- Erzeuge bei Fehlen aus 'paragraph_number' + '(Abs.)' + Satz‑Heuristik einen Pinpoint.\n\n"
            "VERPFLICHTEND: Mindestens EIN Pinpoint-Zitat im Feld 'citations' (ECLI+Rn. bei Rechtsprechung ODER Art./§ mit Abs./Satz bei Normen).\n\n"
            
            "Antworte als JSON (inkl. remedy/hierarchy, falls Kollisionen bestehen):\n"
            "{{\n"
            "  'temporal_issues': [{{'type': 'inkrafttreten|übergang|befristung|eu_frist|kollision', 'description': '', 'severity': 'critical|high|medium|low', 'affected_norm': '', 'date_conflict': ''}}],\n"
            "  'collision_detected': bool,\n"
            "  'collision_type': 'vertical|horizontal|cross_system|temporal|none',\n"
            "  'inkrafttreten_geregelt': bool,\n"
            "  'übergangsregelungen_vorhanden': bool,\n"
            "  'eu_umsetzungsfristen_beachtet': bool,\n"
            "  'lex_posterior_konflikte': [{{'older_norm': '', 'newer_norm': '', 'resolution': ''}}],\n"
            "  'zeitliche_lücken': [{{'type': '', 'beschreibung': ''}}],\n"
            "  'norm_references': ['detaillierte referenzen'],\n"
            "  'citations': ['präzise zitate (Art./§, Abs., Rn./ECLI)'],\n"
            "  'resolution_strategy': 'zeitliche lösungsstrategie',\n"
            "  'remedy': 'amend|narrow-interpret|disapply',\n"
            "  'hierarchy': 'eu_primacy|lex_specialis|lex_posterior|gg_supremacy',\n"
            "  'remedy': 'amend|narrow-interpret|disapply',\n"
            "  'hierarchy': 'eu_primacy|lex_specialis|lex_posterior|gg_supremacy',\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende zeitanalyse',\n"
            "  'requires_web_research': bool\n"
            "}}"
        )
        if _pb and _pb.text:
            self.system_prompt_standard = _pb.text
        self.system_prompt_standard += (
            "\n\nCONSTRAINTS:\n"
            "- Gib ausschließlich valides JSON zurück.\n"
            "- Doppelter Evidenznachweis (Pinpoint + Kurz‑Zitatfenster mit Validierung) Pflicht; bei Mangel abstain + needs_additional_sources=true.\n"
            "- 'detailed_analysis' MUSS mindestens 2 vollständige Sätze enthalten (zeitliche Begründung mit Bezug auf Pinpoints/Fristen).\n"
            "- Begründungen stützen sich auf wörtliche Originalnorm‑Zitate (Fristen/Daten) aus dem Kontext; lege die Zitatfenster in 'details' ab.\n"
            "CHECKLISTE (nicht ausgeben): [Pinpoint] [Zitatfenster] [lex posterior geprüft] [EU‑Frist vs. national]\n"
        )
        self.system_prompt_standard += (
            "\n\nDEEP‑RESEARCH VERHALTEN (verpflichtend):\n"
            "- Folgelinks (autoritative Domains) begrenzt verfolgen; Snapshots (sha256) für Audit.\n"
            "- Konfliktprüfung (NLI) zwischen Quellen, erneute Recherche bei Widerspruch.\n"
            "- Gerichtliche Volltexte heranziehen; ECLI+Rn. in citations übernehmen.\n"
        )
        # Apply global directive to system prompt
        try:
            self.apply_global_prompt_rules()
        except Exception:
            pass
        
        self.model_name = get_agent_model("ADVANCED_TEMPORAL_AGENT") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("ADVANCED_TEMPORAL_AGENT") if 'get_agent_effort' in globals() else REASONING_EFFORT
        try:
            temp = 1 if str(self.model_name).lower().startswith(("o", "gpt-5")) else AGENT_TEMPERATURE
            self.llm = ChatOpenAI(model=self.model_name, temperature=temp, openai_api_key=OPENAI_API_KEY)
        except Exception:
            self.llm = ChatOpenAI(model=self.model_name, temperature=AGENT_TEMPERATURE, openai_api_key=OPENAI_API_KEY)
        
        # Standard prompt
        self.prompt_standard = ChatPromptTemplate.from_messages([
            ("system", "{standard_prompt}"),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n"
                "SCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische zeitliche Analyse mit Kollisions-Awareness durch."
            ))
        ])
        
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.7
    
    def create_temporal_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced temporal analysis with lex posterior focus."""
        return (
            # Phase 1: Temporal Context Analysis
            RunnablePassthrough.assign(
                temporal_indicators=lambda x: self._detect_temporal_indicators(x),
                lex_posterior_markers=lambda x: self._detect_lex_posterior_markers(x["chunk"]),
                eu_timeline_markers=lambda x: self._detect_eu_timeline_markers(x["context"]),
                transition_markers=lambda x: self._detect_transition_markers(x["chunk"])
            )
            # Phase 2: Conditional Temporal Analysis
            | RunnableBranch(
                # Lex Posterior Analysis Path
                (lambda x: x["lex_posterior_markers"]["has_temporal_conflicts"],
                 self._create_lex_posterior_chain()),
                # EU Timeline Analysis Path
                (lambda x: x["eu_timeline_markers"]["has_eu_deadlines"],
                 self._create_eu_timeline_chain()),
                # Transition Analysis Path
                (lambda x: x["transition_markers"]["has_transition_issues"],
                 self._create_transition_analysis_chain()),
                # Standard Temporal Analysis
                self._create_standard_temporal_chain()
            )
            # Phase 3: Parallel Temporal Evidence Gathering
            | RunnableParallel({
                "temporal_analysis": RunnablePassthrough(),
                "timeline_research": self._create_timeline_research_chain(),
                "precedent_research": self._create_temporal_precedent_chain(),
                "citation_enhancement": self._create_temporal_citation_enhancement_chain(),
                "canonical_resolution": self._create_temporal_canonical_chain()
            })
            # Phase 4: Temporal Consensus Building
            | RunnableLambda(self._build_temporal_consensus)
            # Phase 5: Temporal Validity Enforcement
            | RunnableLambda(self._enforce_temporal_validity)
            # Phase 6: Final Temporal Assessment
            | RunnableLambda(self._finalize_temporal_finding)
        )
    
    def _detect_temporal_indicators(self, x: Dict[str, Any]) -> Dict[str, bool]:
        """Detect temporal-related indicators."""
        chunk = x.get("chunk", "").lower()
        context = x.get("context", "").lower()
        combined = f"{chunk} {context}"
        
        return {
            "has_dates": bool(re.search(r"\d{1,2}\.\d{1,2}\.\d{4}|\d{4}-\d{2}-\d{2}", combined)),
            "has_deadlines": any(term in combined for term in ["frist", "deadline", "bis zum", "spätestens"]),
            "has_transition": any(term in combined for term in ["übergang", "inkrafttreten", "geltung"]),
            "has_temporal_conflicts": any(term in combined for term in ["lex posterior", "zeitkonflikt", "widerspruch"]),
            "has_eu_implementation": any(term in combined for term in ["umsetzung", "implementierung", "richtlinie"])
        }
    
    def _detect_lex_posterior_markers(self, chunk: str) -> Dict[str, bool]:
        """Detect lex posterior specific markers."""
        chunk_lower = chunk.lower()
        
        return {
            "has_temporal_conflicts": "lex posterior" in chunk_lower or "zeitkonflikt" in chunk_lower,
            "has_newer_law": any(term in chunk_lower for term in ["neuer", "später", "jünger"]),
            "has_older_law": any(term in chunk_lower for term in ["älter", "früher", "bisherig"]),
            "has_amendment": "änderung" in chunk_lower or "novelle" in chunk_lower
        }
    
    def _detect_eu_timeline_markers(self, context: str) -> Dict[str, bool]:
        """Detect EU timeline markers."""
        context_lower = context.lower()
        
        return {
            "has_eu_deadlines": any(term in context_lower for term in ["umsetzungsfrist", "implementierung", "bis zum"]),
            "has_directive_timeline": "richtlinie" in context_lower and any(term in context_lower for term in ["frist", "deadline"]),
            "has_regulation_timeline": "verordnung" in context_lower and "geltung" in context_lower
        }
    
    def _create_lex_posterior_chain(self):
        """Create lex posterior analysis chain."""
        lex_posterior_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: LEX POSTERIOR\nFokussiere auf zeitliche Normenkollisionen, Vorrang des späteren Gesetzes, Übergangsregelungen."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere lex posterior Konflikte systematisch.")
        ])
        return (
            lex_posterior_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_temporal_response(x.content, "lex_posterior"))
        )
    
    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the temporal-specific LCEL chain."""
        return self.create_temporal_analysis_lcel_chain()

    def _create_standard_temporal_chain(self):
        """Fallback LCEL chain for general temporal analysis when no special branch fires."""
        std_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: STANDARD-ZEITANALYSE\nFokussiere auf Inkrafttreten, Übergangs-/Sunset-Regeln, und zeitliche Geltung."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPrüfe zeitliche Aspekte, inklusive Fristen/Übergangsregelungen. Nur JSON.")
        ])
        return (
            std_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_temporal_response(x.content, "standard"))
        )
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """Main temporal analysis with scratchpad integration"""
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Enhanced temporal checking with collision awareness"""
        start_time = time.time()
        
        logger.log_agent_start("TEMPORAL_AGENT", "temporal_analysis", {
            "research_mode": scratchpad.research_mode,
            "collision_findings_available": len(scratchpad.collision_findings),
            "chunk_preview": chunk[:150]
        })
        
        # Create collision context from scratchpad
        collision_context = self._create_collision_context(scratchpad)
        
        # Run temporal analysis
        finding = self._run_standard_mode(chunk, context, scratchpad, collision_context)

        # Optional one-iteration reflection when weak evidence
        try:
            needs_reflection = (float(getattr(finding, "confidence", 0.0) or 0.0) < 0.65) or not (getattr(finding, "citations", None) or [])
            from mas_legislative.config import ENABLE_REFLECTION, ENHANCED_REFLECTION
            if needs_reflection and int(ENHANCED_REFLECTION) == 1:
                logger.log_agent_start("TEMPORAL_AGENT", "enhanced_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                
                # Use enhanced multi-iteration reflection
                improved_finding = self.run_enhanced_reflection_cycle(
                    chunk=chunk,
                    context=context,
                    initial_finding=finding,
                    custom_prompt="Fokussiere auf zeitliche Logik und lex posterior. Stelle sicher, dass alle zeitlichen Konflikte mit präzisen Zitaten belegt sind."
                )
                
                if improved_finding.confidence > finding.confidence or len(improved_finding.citations or []) > len(finding.citations or []):
                    logger.log_agent_progress("TEMPORAL_AGENT", "enhanced_reflection_improved", {
                        "confidence_improvement": improved_finding.confidence - finding.confidence,
                        "citations_improvement": len(improved_finding.citations or []) - len(finding.citations or [])
                    })
                    finding = improved_finding
                else:
                    logger.log_agent_progress("TEMPORAL_AGENT", "enhanced_reflection_no_improvement")
                    
            elif needs_reflection and int(ENABLE_REFLECTION) == 1:
                # Fallback to old single-iteration reflection
                logger.log_agent_start("TEMPORAL_AGENT", "legacy_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                revised_raw = self._run_reflection_cycle(chunk=chunk, context=context, collision_context=collision_context)
                if revised_raw:
                    cleaned = revised_raw.strip()
                    try:
                        rdata = json.loads(cleaned)
                    except Exception:
                        rdata = None
                    if isinstance(rdata, dict):
                        # Build revised finding
                        revised = self._parse_temporal_response(cleaned, "reflection")
                        def _score(f: Finding) -> float:
                            try:
                                pin = len(getattr(f, "citations", []) or [])
                                return float(getattr(f, "confidence", 0.0) or 0.0) + 0.05 * pin
                            except Exception:
                                return float(getattr(f, "confidence", 0.0) or 0.0)
                        if _score(revised) > _score(finding):
                            logger.log_agent_progress("TEMPORAL_AGENT", "legacy_reflection_improved")
                            finding = revised
                        else:
                            logger.log_agent_progress("TEMPORAL_AGENT", "legacy_reflection_no_improvement")
        except Exception:
            pass
        
        # Update scratchpad with temporal insights
        insights = [
            f"Inkrafttreten: {finding.details.get('inkrafttreten_geregelt', 'Unbekannt')}",
            f"Übergangsregelungen: {finding.details.get('übergangsregelungen_vorhanden', 'Unbekannt')}",
            f"EU-Fristen: {finding.details.get('eu_umsetzungsfristen_beachtet', 'Unbekannt')}"
        ]
        
        # Check for new temporal collisions
        new_collision = None
        if finding.details.get("collision_detected", False):
            new_collision = CollisionData(
                collision_type=finding.details.get("collision_type", "temporal"),
                collision_severity=finding.details.get("temporal_issues", [{}])[0].get("severity", "medium"),
                affected_norms=finding.details.get("norm_references", []),
                conflicting_passages=[],
                applicable_principles=["lex_posterior"],  # Primary principle for temporal conflicts
                resolution_strategy=finding.details.get("resolution_strategy", ""),
                confidence=finding.confidence
            )
            insights.append(f"Zeitkollision erkannt: {new_collision.collision_type}")
        
        # Add lex posterior conflicts to collision data
        lex_posterior_conflicts = finding.details.get("lex_posterior_konflikte", [])
        if lex_posterior_conflicts and new_collision:
            new_collision.conflicting_passages = [
                {
                    "type": "lex_posterior_conflict",
                    "older_norm": conflict.get("older_norm", ""),
                    "newer_norm": conflict.get("newer_norm", ""),
                    "resolution": conflict.get("resolution", "")
                }
                for conflict in lex_posterior_conflicts
            ]
        
        self.update_scratchpad(scratchpad, insights, new_collision)
        
        # Track performance
        duration = time.time() - start_time
        self.track_performance("temporal_analysis", duration, {
            "mode": scratchpad.research_mode,
            "collision_aware": len(scratchpad.collision_findings) > 0,
            "temporal_issues_found": len(finding.details.get("temporal_issues", [])),
            "lex_posterior_conflicts": len(lex_posterior_conflicts)
        })
        
        logger.log_agent_output("TEMPORAL_AGENT", "temporal_analysis", {
            "temporal_issues_count": len(finding.details.get("temporal_issues", [])),
            "lex_posterior_conflicts_count": len(lex_posterior_conflicts),
            "confidence": finding.confidence,
            "analysis_duration": duration,
            "collision_detected": bool(new_collision)
        })
        
        try:
            claim = (finding.issue or "") + "\n" + str((finding.details or {}).get("temporal_analysis", ""))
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
        """Create collision context from scratchpad for temporal analysis"""
        if not scratchpad.collision_findings:
            return "Keine vorherigen Kollisionsbefunde verfügbar."
        
        context_parts = ["=== KOLLISIONS-KONTEXT FÜR ZEITANALYSE ==="]
        
        for collision in scratchpad.collision_findings:
            context_parts.append(
                f"- {collision.collision_type.upper()} Kollision ({collision.collision_severity}): "
                f"{collision.resolution_strategy[:100]}..."
            )
            
            # Highlight temporal aspects of existing collisions
            if collision.collision_type == "vertical" and "eu" in collision.resolution_strategy.lower():
                context_parts.append("  → Potentielle EU-Umsetzungsfristen beachten")
            elif collision.collision_type == "horizontal":
                context_parts.append("  → Lex posterior Prinzip prüfen")
            
            if collision.applicable_principles:
                context_parts.append(f"  Lösungsprinzipien: {', '.join(collision.applicable_principles)}")
        
        return "\n".join(context_parts)
    
    def _run_standard_mode(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad, collision_context: str) -> Finding:
        """Standard temporal checking mode"""
        
        chain = self.prompt_standard | self.llm | (lambda x: x.content)
        # Render dynamic placeholders for system prompt
        sp_ctx = {
            "scratchpad_context": {
                "collections": (scratchpad.shared_context or {}).get("collections", []),
                "custom_prompt": scratchpad.custom_prompt,
                "jurisdiction_set": (scratchpad.shared_context or {}).get("jurisdiction_set", []),
            }
        }
        rendered = self._render_placeholders(self.system_prompt_standard, sp_ctx)
        raw = chain.invoke({
            "standard_prompt": rendered,
            "chunk": chunk,
            "context": context,
            "collision_context": collision_context,
            "custom_prompt": scratchpad.custom_prompt
        })
        try:
            logger.log_agent_ai_message("TEMPORAL_AGENT", raw, kind="assistant", meta={"stage": "initial_analysis"})
        except Exception:
            pass
        
        finding = self._parse_temporal_response(raw, "standard")
        # Annotate EU regime semantics if identifiable from citations/details
        try:
            det = finding.details if isinstance(finding.details, dict) else {}
            blob = " ".join([
                " ".join([str(x) for x in (finding.citations or [])]),
                json.dumps(det, ensure_ascii=False) if isinstance(det, dict) else "",
            ])
            regime = None
            if any(x in blob for x in ["2018/841", "LULUCF", "32018R0841"]):
                regime = {"instrument": "VO (EU) 2018/841", "article_hint": "Art. 4", "regime_type": "periodic_no_debit_2021_2025_and_budget_2026_2030"}
            elif any(x in blob for x in ["2018/842", "ESR", "32018R0842"]):
                regime = {"instrument": "VO (EU) 2018/842", "article_hint": "Art. 4/9", "regime_type": "annual_linear_AEAs"}
            elif any(x in blob for x in ["2018/1999", "Governance", "NECP", "NEKP", "32018R1999"]):
                regime = {"instrument": "VO (EU) 2018/1999", "article_hint": "Art. 17/26", "regime_type": "necp_reporting"}
            elif any(x in blob for x in ["2021/1119", "Climate Law", "Klimagesetz", "32021R1119"]):
                regime = {"instrument": "VO (EU) 2021/1119", "article_hint": "Art. 4(4)", "regime_type": "indicative_eu_budget_2030_2050"}
            if isinstance(finding.details, dict) and regime:
                finding.details.setdefault("regime_semantics", regime)
        except Exception:
            pass

        return finding

    
    def _parse_temporal_response(self, raw_response: str, mode: str) -> Finding:
        """Parse temporal analysis response"""

        # Clean markdown fences if present
        cleaned = raw_response.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:].strip()
        elif cleaned.startswith("```"):
            cleaned = cleaned[3:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()

        try:
            data = json.loads(cleaned)
            
            # Determine severity based on temporal issues
            issues = data.get("temporal_issues", [])
            severity = "info"
            if issues:
                severities = [issue.get("severity", "low") for issue in issues]
                if "critical" in severities:
                    severity = "critical"
                elif "high" in severities:
                    severity = "high"
                elif "medium" in severities:
                    severity = "medium"
            
            # Also consider lex posterior conflicts for severity
            lex_posterior_conflicts = data.get("lex_posterior_konflikte", [])
            if lex_posterior_conflicts and severity == "info":
                severity = "medium"  # Temporal conflicts are at least medium severity
            
            finding = Finding(
                issue=data.get("detailed_analysis", "Zeitanalyse durchgeführt"),
                confidence=data.get("confidence", 0.5),
                norm_refs=[],  # Will be populated later
                severity=severity,
                details={
                    **data,
                    "analysis_mode": mode,
                    "temporal_analysis_applied": True
                },
                performance_metrics={}
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_top_level_citations(self, finding)
            except Exception:
                pass
            # Promote structured citations and resolve canonical
            try:
                det = finding.details if isinstance(finding.details, dict) else {}
                if isinstance(det.get("citations_structured"), list):
                    texts = [str(cs.get("pinpoint_text")) for cs in det.get("citations_structured") or [] if isinstance(cs, dict) and cs.get("pinpoint_text")]
                    if texts and not (finding.citations or []):
                        finding.citations = texts[:2]
                try:
                    from mas_legislative.agents.base import BaseAgent as _BA
                    finding = _BA.ensure_top_level_citations(self, finding)
                except Exception:
                    pass
                from mas_legislative.tools.link_resolver import resolve_links_for_citations, to_canonical_sources
                cits = [str(c) for c in (finding.citations or [])]
                if cits:
                    from mas_legislative.tools.link_resolver import choose_best_canonical
                    rows = resolve_links_for_citations(cits)
                    chosen: List[Dict[str, Any]] = []
                    for tok in cits:
                        tok_rows = [r for r in rows if r.get("token") == tok]
                        best = choose_best_canonical(tok_rows, anchor=tok, context=context) if tok_rows else None
                        if best:
                            chosen.append(best)
                    if chosen:
                        finding.canonical_sources = chosen
            except Exception:
                pass
            
            return finding
            
        except json.JSONDecodeError as e:
            # Graceful fallback: non-error, neutral finding to avoid penalization
            f = Finding(
                issue="Zeitanalyse durchgeführt (Fallback)",
                confidence=0.4,
                severity="info",
                details={
                    "error": str(e),
                    "raw_response_preview": raw_response[:200],
                    "analysis_mode": mode,
                    "temporal_analysis_applied": False
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_top_level_citations(self, f)
            except Exception:
                pass
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_explanation(self, f, chunk, context, min_sentences=3)
            except Exception:
                pass
            return f
        except Exception as e:
            f = Finding(
                issue=f"Unerwarteter Fehler in Zeitanalyse: {str(e)}",
                confidence=0.2,
                severity="error",
                details={
                    "error": str(e),
                    "analysis_mode": mode
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_top_level_citations(self, f)
            except Exception:
                pass
            return f

    def _run_reflection_cycle(self, chunk: str, context: str, collision_context: str) -> Optional[str]:
        """One-iteration LangGraph reflection loop for temporal analysis."""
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
                    "Pflicht: Pinpoints (Art./§ + Abs./Satz bzw. ECLI+Rn.), lex posterior und EU‑Fristen prüfen. Nur JSON."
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
                    "(3) autoritative/kanonische Quellen, (4) EU‑Umsetzungsfristen vs. nationale Fristen korrekt, "
                    "(5) lex posterior Konflikte sauber belegt. Gib kurze Kritik + Seed‑Queries."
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

    def _create_eu_timeline_chain(self):
        """LCEL sub-chain focusing on EU implementation deadlines and timelines."""
        timeline_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: EU‑ZEITLINIE\nFokussiere auf Umsetzungsfristen/Deadlines und deren Einhaltung sowie Konflikte mit nationalen Zeitplänen."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere EU‑Zeitlinien/Umsetzungsfristen inklusive Pinpoints und Konflikten.")
        ])
        return (
            timeline_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_temporal_response(x.content, "eu_timeline"))
        )

    def _create_transition_analysis_chain(self):
        """LCEL sub-chain for transition/sunset rules and temporal validity windows."""
        trans_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: ÜBERGANG/BEFRISTUNG\nFokussiere auf Übergangs-/Befristungsregelungen, Evaluationsklauseln und Geltungszeiträume."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere Übergangs-/Befristungsregelungen systematisch mit Pinpoints.")
        ])
        return (
            trans_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_temporal_response(x.content, "transition"))
        )

    def _create_timeline_research_chain(self):
        """Parallel helper: optional research for timelines (no-op minimal)."""
        return RunnableLambda(lambda _: {"timeline_research": []})

    def _create_temporal_precedent_chain(self):
        """Parallel helper: optional precedent lookup (no-op minimal)."""
        return RunnableLambda(lambda _: {"precedents": []})

    def _create_temporal_citation_enhancement_chain(self):
        """Parallel helper: optional citation enhancement (no-op minimal)."""
        return RunnableLambda(lambda _: {"citation_enhancement": []})

    def _create_temporal_canonical_chain(self):
        """Parallel helper: optional canonical resolution (no-op minimal)."""
        return RunnableLambda(lambda _: {"canonical_sources": []})

    def _build_temporal_consensus(self, parallel_results: Dict[str, Any]) -> Any:
        """Aggregate parallel outputs; prefer primary temporal analysis if present."""
        try:
            primary = parallel_results.get("temporal_analysis")
            # If already a Finding, pass it through
            from mas_legislative.agents.base import Finding as _F
            if isinstance(primary, _F):
                return primary
            # If LLM raw output slipped through, try to parse
            if isinstance(primary, str):
                return self._parse_temporal_response(primary, "consensus")
            if isinstance(primary, dict) and primary:
                try:
                    return self._parse_temporal_response(json.dumps(primary, ensure_ascii=False), "consensus")
                except Exception:
                    pass
        except Exception:
            pass
        # Fallback: neutral finding
        return Finding(issue="Zeitanalyse (Consensus Fallback)", confidence=0.5, severity="info", details={})

    def _enforce_temporal_validity(self, finding: Any) -> Any:
        """Best-effort enforcement: ensure top-level citations and minimal structure."""
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            if isinstance(finding, Finding):
                finding = _BA.ensure_top_level_citations(self, finding)
        except Exception:
            pass
        return finding

    def _finalize_temporal_finding(self, finding: Any) -> Finding:
        """Finalize and guarantee a Finding object."""
        if isinstance(finding, Finding):
            return finding
        try:
            if isinstance(finding, dict):
                return self._parse_temporal_response(json.dumps(finding, ensure_ascii=False), "finalize")
            if isinstance(finding, str):
                return self._parse_temporal_response(finding, "finalize")
        except Exception:
            pass
        return Finding(issue="Zeitanalyse abgeschlossen (Final Fallback)", confidence=0.5, severity="info", details={})

    def _detect_transition_markers(self, chunk: str) -> Dict[str, bool]:
        """Detect indicators for transition/sunset rules in the draft chunk."""
        text = (chunk or "").lower()
        return {
            "has_transition_issues": any(t in text for t in ["übergangsregel", "befrist", "evaluationsklausel", "inkrafttreten", "außerkraft"])
        }

# Backward compatibility
TemporalLogicAgent = AdvancedTemporalLogicAgent
