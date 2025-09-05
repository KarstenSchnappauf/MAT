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
from mas_legislative.utils.logger import logger
from mas_legislative.utils.prompt_loader import load_prompt

class AdvancedLanguageReviewer(BaseAgent):
    """
    Advanced Language Reviewer mit Kollisions-Awareness für:
    - Sprachliche Klarheit und Verständlichkeit
    - Rechtsterminologie und Konsistenz  
    - Sprachliche Kollisionen zwischen Gesetzen
    - EU-deutsche Terminologie-Harmonisierung
    """
    
    def __init__(self):
        super().__init__()
        
        _pb = load_prompt("language_reviewer", lang="de")
        self.system_prompt_standard = (
            "Du bist ein spezialisierter Sprachanalyst für deutsche und EU-Rechtsanalyse mit "
            "KOLLISIONS-AWARENESS. Prüfe SYSTEMATISCH:\n\n"
            
            "**DEUTSCHE RECHTSSPRACHE:**\n"
            "- Verständlichkeit und Klarheit der Formulierungen?\n"
            "- Konsistente Verwendung von Rechtsbegriffen?\n"
            "- Vermeidung von Amtsdeutsch und Nominalstil?\n"
            "- Gender-gerechte Sprache nach aktuellen Standards?\n"
            "- Präzision der Rechtsterminologie?\n\n"
            
            "**EU-DEUTSCHE TERMINOLOGIE-HARMONISIERUNG:**\n"
            "- Terminologiekollisionen zwischen EU- und deutschem Recht?\n"
            "- Korrekte Übersetzung/Übernahme von EU-Rechtsbegriffen?\n"
            "- Sprachliche Inkompatibilitäten bei Richtlinien-Umsetzung?\n\n"
            
            "**SPRACHLICHE KOLLISIONS-DETEKTION:**\n"
            "- **Vertikale Konflikte:** EU-Terminologie vs. deutsche Rechtsbegriffe\n"
            "- **Horizontale Konflikte:** Inkonsistente Begrifflichkeiten zwischen deutschen Gesetzen\n"
            "- **Systemübergreifende Konflikte:** Verschiedene Fachsprachen\n\n"
            
            "**SPRACHLICHE LÖSUNGSPRINZIPIEN:**\n"
            "- Lex superior: EU-Terminologie bei Unionsrecht\n"
            "- Lex specialis: Fachspezifische Begriffe vor allgemeinen\n"
            "- Sprachliche Kohärenz: Einheitliche Terminologie innerhalb Rechtsgebiet\n\n"
            
            "**DETAILLIERTE SPRACHREFERENZIERUNG:**\n"
            "- Exakte Begriffsdefinitionen und Verwendungskontext\n"
            "- Vollständige Terminologie-Konsistenz-Prüfung\n"
            "- Relevante Sprachrichtlinien und -standards\n\n"
            
            "Nutze verfügbare METADATEN (legal_terms, law_title) für präzise Sprachanalyse.\n\n"
            "PINPOINT & METADATA HANDLING (verpflichtend):\n"
            "- Wenn 'metadata.pinpoint'/'metadata.anchor' vorhanden ist, verwende sie als Primärzitat und lege 'details.anchors' an.\n"
            "- Nutze 'law_title'/'parent_law.law_abbreviation' als LAW‑HINTS zur Vervollständigung der Zitation.\n"
            "- Formuliere daraus präzise Queries für Folge‑Retrieval, falls Confidence niedrig ist.\n\n"
            "VERPFLICHTEND: Mindestens EIN Pinpoint-Zitat im Feld 'citations' (ECLI+Rn. bei Rechtsprechung ODER Art./§ mit Abs./Satz bei Normen).\n\n"
            
            "Antworte als JSON (inkl. remedy/hierarchy/citations bei Kollisionen):\n"
            "{{\n"
            "  'language_issues': [{{'type': 'klarheit|konsistenz|terminologie|gender|kollision', 'description': '', 'severity': 'critical|high|medium|low', 'affected_term': '', 'suggested_improvement': ''}}],\n"
            "  'collision_detected': bool,\n"
            "  'collision_type': 'vertical|horizontal|cross_system|terminological|none',\n"
            "  'verständlichkeit_score': 0.0-1.0,\n"
            "  'terminologie_konsistenz': bool,\n"
            "  'eu_terminologie_kompatibel': bool,\n"
            "  'gender_konform': bool,\n"
            "  'amtsdeutsch_probleme': [{{'text': '', 'verbesserung': ''}}],\n"
            "  'terminologie_konflikte': [{{'eu_begriff': '', 'deutscher_begriff': '', 'empfehlung': ''}}],\n"
            "  'inkonsistente_begriffe': [{{'begriff1': '', 'begriff2': '', 'kontext': '', 'lösung': ''}}],\n"
            "  'norm_references': ['detaillierte referenzen'],\n"
            "  'citations': ['präzise zitate (Art./§, Abs., Rn./ECLI)'],\n"
            "  'style_score': 0.0-1.0,\n"
            "  'resolution_strategy': 'sprachliche lösungsstrategie',\n"
            "  'remedy': 'amend|narrow-interpret|disapply',\n"
            "  'hierarchy': 'eu_primacy|lex_specialis|lex_posterior|gg_supremacy',\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende sprachanalyse',\n"
            "  'requires_web_research': bool,\n"
            "  'manipulation_flags': ['übertreibung'|'absolutismen'|'angstrhetorik'|'interpunktionsdruck'|...],\n"
            "  'manipulation_score': 0.0-1.0\n"
            "}}"
        )
        if _pb and _pb.text:
            self.system_prompt_standard = _pb.text
        self.system_prompt_standard += (
            "\n\nCONSTRAINTS:\n"
            "- Gib ausschließlich valides JSON zurück.\n"
            "- Doppelter Evidenznachweis (Pinpoint + Kurz‑Zitatfenster mit Validierung) Pflicht; bei Mangel abstain + needs_additional_sources=true.\n"
            "- 'detailed_analysis' MUSS mindestens 2 vollständige Sätze enthalten (sprachliche Begründung mit Bezug auf die angeführten Pinpoints/Belege).\n"
            "- Wo immer möglich, stütze Dich auf wörtliche Originalnorm‑Zitate (Gesetz/Urteil) aus dem Kontext; lege Zitatfenster in 'details' ab.\n"
            "CHECKLISTE (nicht ausgeben): [Pinpoint] [Zitatfenster] [Terminologiekonflikt belegt]\n"
        )
        # Apply global directive to system prompt
        try:
            self.apply_global_prompt_rules()
        except Exception:
            pass
        
        self.model_name = get_agent_model("ADVANCED_LANGUAGE_REVIEWER") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("ADVANCED_LANGUAGE_REVIEWER") if 'get_agent_effort' in globals() else REASONING_EFFORT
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
        
        # Standard prompt
        self.prompt_standard = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n"
                "SCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                "TERMINOLOGIE_KONTEXT:\n{terminology_context}\n\n"
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische Sprachanalyse mit Kollisions-Awareness durch."
            ))
        ])
        
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.7
    
    def create_language_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced language analysis with terminology focus."""
        return (
            # Phase 1: Language Context Analysis
            RunnablePassthrough.assign(
                terminology_indicators=lambda x: self._detect_terminology_indicators(x),
                manipulation_markers=lambda x: self._detect_manipulation_markers(x["chunk"]),
                eu_terminology_markers=lambda x: self._detect_eu_terminology_markers(x["context"]),
                clarity_indicators=lambda x: self._assess_clarity_indicators(x["chunk"])
            )
            # Phase 2: Conditional Language Analysis
            | RunnableBranch(
                # Terminology Conflict Analysis Path
                (lambda x: x["terminology_indicators"]["has_terminology_conflicts"],
                 self._create_terminology_conflict_chain()),
                # Manipulation Detection Path
                (lambda x: x["manipulation_markers"]["high_manipulation_risk"],
                 self._create_manipulation_analysis_chain()),
                # EU Terminology Compatibility Path
                (lambda x: x["eu_terminology_markers"]["has_eu_terminology_issues"],
                 self._create_eu_terminology_chain()),
                # Standard Language Analysis
                self._create_standard_language_chain()
            )
            # Phase 3: Parallel Language Evidence Gathering
            | RunnableParallel({
                "language_analysis": RunnablePassthrough(),
                "terminology_research": self._create_terminology_research_chain(),
                "clarity_assessment": self._create_clarity_assessment_chain(),
                "citation_enhancement": self._create_language_citation_enhancement_chain(),
                "canonical_resolution": self._create_language_canonical_chain()
            })
            # Phase 4: Language Quality Consensus
            | RunnableLambda(self._build_language_consensus)
            # Phase 5: Language Quality Enforcement
            | RunnableLambda(self._enforce_language_quality)
            # Phase 6: Final Language Assessment
            | RunnableLambda(self._finalize_language_finding)
        )
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """Main language analysis with scratchpad integration"""
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Enhanced language checking with collision awareness"""
        start_time = time.time()
        
        logger.log_agent_start("ADVANCED_LANGUAGE_REVIEWER", "language_analysis", {
            "research_mode": scratchpad.research_mode,
            "collision_findings_available": len(scratchpad.collision_findings),
            "chunk_preview": chunk[:150]
        })
        
        # Create collision context from scratchpad
        collision_context = self._create_collision_context(scratchpad)
        
        # Create terminology context for language analysis
        terminology_context = self._create_terminology_context(chunk, context)
        
        # Run language analysis
        finding = self._run_standard_mode(chunk, context, scratchpad, collision_context, terminology_context)

        # Optional one-iteration reflection when weak evidence
        try:
            needs_reflection = (float(getattr(finding, "confidence", 0.0) or 0.0) < 0.65) or not (getattr(finding, "citations", None) or [])
            from mas_legislative.config import ENABLE_REFLECTION, ENHANCED_REFLECTION
            if needs_reflection and int(ENHANCED_REFLECTION) == 1:
                logger.log_agent_start("ADVANCED_LANGUAGE_REVIEWER", "enhanced_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                
                # Use enhanced multi-iteration reflection
                improved_finding = self.run_enhanced_reflection_cycle(
                    chunk=chunk,
                    context=context,
                    initial_finding=finding,
                    custom_prompt="Fokussiere auf Sprachqualität und Terminologie. Stelle sicher, dass alle sprachlichen Probleme mit präzisen Zitaten belegt sind."
                )
                
                if improved_finding.confidence > finding.confidence or len(improved_finding.citations or []) > len(finding.citations or []):
                    logger.log_agent_progress("ADVANCED_LANGUAGE_REVIEWER", "enhanced_reflection_improved", {
                        "confidence_improvement": improved_finding.confidence - finding.confidence,
                        "citations_improvement": len(improved_finding.citations or []) - len(finding.citations or [])
                    })
                    finding = improved_finding
                else:
                    logger.log_agent_progress("ADVANCED_LANGUAGE_REVIEWER", "enhanced_reflection_no_improvement")
                    
            elif needs_reflection and int(ENABLE_REFLECTION) == 1:
                # Fallback to old single-iteration reflection
                logger.log_agent_start("ADVANCED_LANGUAGE_REVIEWER", "legacy_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(finding, "confidence", 0.0),
                    "citations_count": len(getattr(finding, "citations", []) or [])
                })
                revised_raw = self._run_reflection_cycle(chunk=chunk, context=context, collision_context=collision_context, terminology_context=terminology_context)
                if revised_raw:
                    try:
                        rdata = json.loads(revised_raw.strip())
                    except Exception:
                        rdata = None
                    if isinstance(rdata, dict):
                        revised = self._parse_language_response(revised_raw, "reflection")
                        def _score(f: Finding) -> float:
                            try:
                                pin = len(getattr(f, "citations", []) or [])
                                return float(getattr(f, "confidence", 0.0) or 0.0) + 0.05 * pin
                            except Exception:
                                return float(getattr(f, "confidence", 0.0) or 0.0)
                        if _score(revised) > _score(finding):
                            logger.log_agent_progress("ADVANCED_LANGUAGE_REVIEWER", "legacy_reflection_improved")
                            finding = revised
                        else:
                            logger.log_agent_progress("ADVANCED_LANGUAGE_REVIEWER", "legacy_reflection_no_improvement")
        except Exception:
            pass
        
        # Update scratchpad with language insights
        insights = [
            f"Verständlichkeit: {finding.details.get('verständlichkeit_score', 'Unbekannt')}",
            f"Terminologie: {finding.details.get('terminologie_konsistenz', 'Unbekannt')}",
            f"EU-Kompatibilität: {finding.details.get('eu_terminologie_kompatibel', 'Unbekannt')}",
            f"Style Score: {finding.details.get('style_score', 'Unbekannt')}"
        ]
        
        # Check for new linguistic collisions
        new_collision = None
        if finding.details.get("collision_detected", False):
            new_collision = CollisionData(
                collision_type=finding.details.get("collision_type", "terminological"),
                collision_severity=finding.details.get("language_issues", [{}])[0].get("severity", "medium"),
                affected_norms=finding.details.get("norm_references", []),
                conflicting_passages=[],
                applicable_principles=["linguistic_coherence"],  # Primary principle for language issues
                resolution_strategy=finding.details.get("resolution_strategy", ""),
                confidence=finding.confidence
            )
            insights.append(f"Sprachkollision erkannt: {new_collision.collision_type}")
        
        # Add terminology conflicts to collision data
        terminology_conflicts = finding.details.get("terminologie_konflikte", [])
        if terminology_conflicts and new_collision:
            new_collision.conflicting_passages = [
                {
                    "type": "terminology_conflict",
                    "eu_term": conflict.get("eu_begriff", ""),
                    "german_term": conflict.get("deutscher_begriff", ""),
                    "recommendation": conflict.get("empfehlung", "")
                }
                for conflict in terminology_conflicts
            ]
        
        self.update_scratchpad(scratchpad, insights, new_collision)
        
        # Track performance
        duration = time.time() - start_time
        self.track_performance("language_analysis", duration, {
            "mode": scratchpad.research_mode,
            "collision_aware": len(scratchpad.collision_findings) > 0,
            "language_issues_found": len(finding.details.get("language_issues", [])),
            "terminology_conflicts": len(terminology_conflicts),
            "style_score": finding.details.get("style_score", 0)
        })
        
        logger.log_agent_output("ADVANCED_LANGUAGE_REVIEWER", "language_analysis", {
            "language_issues_count": len(finding.details.get("language_issues", [])),
            "terminology_conflicts_count": len(terminology_conflicts),
            "style_score": finding.details.get("style_score", 0),
            "confidence": finding.confidence,
            "analysis_duration": duration,
            "collision_detected": bool(new_collision)
        })
        
        return finding
    
    def _create_collision_context(self, scratchpad: AgentScratchpad) -> str:
        """Create collision context from scratchpad for language analysis"""
        if not scratchpad.collision_findings:
            return "Keine vorherigen Kollisionsbefunde verfügbar."
        
        context_parts = ["=== KOLLISIONS-KONTEXT FÜR SPRACHANALYSE ==="]
        
        for collision in scratchpad.collision_findings:
            context_parts.append(
                f"- {collision.collision_type.upper()} Kollision ({collision.collision_severity}): "
                f"{collision.resolution_strategy[:100]}..."
            )
            
            # Highlight linguistic implications of existing collisions
            if collision.collision_type == "vertical" and "eu" in collision.resolution_strategy.lower():
                context_parts.append("  → EU-Terminologie in deutscher Umsetzung prüfen")
            elif collision.collision_type == "horizontal":
                context_parts.append("  → Sprachliche Konsistenz zwischen Gesetzen prüfen")
        
        return "\n".join(context_parts)
    
    def _create_terminology_context(self, chunk: str, context: str) -> str:
        """Create terminology-specific context for language analysis"""
        
        terminology_indicators = []
        
        # Look for legal terminology in the chunk
        legal_terms = []
        common_legal_terms = [
            "recht", "pflicht", "berechtigt", "verpflichtet", "bestimmt", "regelt",
            "gilt", "anwendung", "vorschrift", "bestimmung", "regelung", "norm"
        ]
        
        for term in common_legal_terms:
            if term in chunk.lower():
                legal_terms.append(term)
        
        if legal_terms:
            terminology_indicators.append(f"Rechtsbegriffe: {', '.join(legal_terms[:5])}")
        
        # Look for EU terminology indicators
        eu_terms = []
        eu_indicators = [
            "richtlinie", "verordnung", "beschluss", "union", "mitgliedstaat",
            "kommission", "rat", "parlament", "vertrag", "unionrecht"
        ]
        
        for term in eu_indicators:
            if term in chunk.lower():
                eu_terms.append(term)
        
        if eu_terms:
            terminology_indicators.append(f"EU-Begriffe: {', '.join(eu_terms[:3])}")
        
        # Look for formal language indicators
        formal_indicators = []
        if any(word in chunk.lower() for word in ["gemäß", "entsprechend", "hinsichtlich", "bezüglich"]):
            formal_indicators.append("Amtssprache erkannt")
        if chunk.count("§") > 0 or chunk.count("Art.") > 0:
            formal_indicators.append("Normverweise erkannt")
        
        if formal_indicators:
            terminology_indicators.extend(formal_indicators)
        
        if terminology_indicators:
            return "TERMINOLOGIE-INDIKATOREN: " + " | ".join(terminology_indicators)
        else:
            return "Keine spezifischen Terminologie-Indikatoren erkannt."
    
    def _run_standard_mode(self, chunk: str, context: str, scratchpad: AgentScratchpad, 
                          collision_context: str, terminology_context: str) -> Finding:
        """Standard language checking mode"""
        
        chain = self.prompt_standard | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk,
            "context": context,
            "collision_context": collision_context,
            "terminology_context": terminology_context,
            "custom_prompt": scratchpad.custom_prompt
        })
        try:
            logger.log_agent_ai_message("LANGUAGE_REVIEWER", raw, kind="assistant", meta={"stage": "initial_analysis"})
        except Exception:
            pass
        
        return self._parse_language_response(raw, "standard")
    
    def _parse_language_response(self, raw_response: str, mode: str) -> Finding:
        """Parse language analysis response"""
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
            
            # Determine severity based on language issues
            issues = data.get("language_issues", [])
            severity = "info"
            if issues:
                severities = [issue.get("severity", "low") for issue in issues]
                if "critical" in severities:
                    severity = "critical"
                elif "high" in severities:
                    severity = "high"
                elif "medium" in severities:
                    severity = "medium"
            
            # Also consider style score for severity
            style_score = data.get("style_score", 1.0)
            if style_score < 0.5 and severity == "info":
                severity = "medium"
            elif style_score < 0.3:
                severity = "high"
            
            # Consider terminology conflicts
            terminology_conflicts = data.get("terminologie_konflikte", [])
            if terminology_conflicts and severity == "info":
                severity = "medium"
            
            # Heuristic+LLM manipulation detector
            manipulation_flags: List[str] = []
            manipulation_score = 0.0
            try:
                text_blob = (data.get("detailed_analysis", "") + "\n" + json.dumps(data))[:3000].lower()
                heuristics = [
                    (r"\bsehr\s+schwerwiegend\b|\bäußerst\b|\bkatastrophal\b|\bskandal\w*\b", 0.15, "übertreibung"),
                    (r"\bimmer\b|\bnie\b|\bzweifellos\b|\bzweifelsfrei\b", 0.1, "absolutismen"),
                    (r"\bverängstig\w*\b|\bangst\b|\bschock\w*\b", 0.1, "angstrhetorik"),
                    (r"!?{2,}$", 0.1, "interpunktionsdruck")
                ]
                import re
                for pat, inc, tag in heuristics:
                    if re.search(pat, text_blob, flags=re.IGNORECASE):
                        manipulation_score += inc
                        manipulation_flags.append(tag)
                manipulation_score = float(max(0.0, min(1.0, manipulation_score)))
            except Exception:
                manipulation_score = 0.0

            finding = Finding(
                issue=data.get("detailed_analysis", "Sprachanalyse durchgeführt"),
                confidence=data.get("confidence", 0.5),
                norm_refs=[],  # Will be populated later
                severity=severity,
                details={
                    **data,
                    "analysis_mode": mode,
                    "language_analysis_applied": True,
                    "manipulation_flags": manipulation_flags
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
                    canon = to_canonical_sources(resolve_links_for_citations(cits))
                    if canon:
                        finding.canonical_sources = canon
            except Exception:
                pass
            finding.manipulation_score = manipulation_score
            
            return finding
            
        except json.JSONDecodeError as e:
            # Graceful fallback: non-error, neutral finding to avoid penalization
            f = Finding(
                issue="Sprachanalyse durchgeführt (Fallback)",
                confidence=0.4,
                severity="info",
                details={
                    "error": str(e),
                    "raw_response_preview": raw_response[:200],
                    "analysis_mode": mode,
                    "language_analysis_applied": False
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_top_level_citations(self, f)
            except Exception:
                pass
            return f
        except Exception as e:
            f = Finding(
                issue=f"Unerwarteter Fehler in Sprachanalyse: {str(e)}",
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

    def _run_reflection_cycle(self, chunk: str, context: str, collision_context: str, terminology_context: str) -> Optional[str]:
        """One-iteration LangGraph reflection loop for language analysis."""
        try:
            builder = MessageGraph()

            def generate_node(state):
                reflection_text = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "reflection":
                        reflection_text = m.content
                        break
                user = (
                    f"DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n---\nSCRATCHPAD_KOLLISIONEN:\n{collision_context}\n---\nTERMINOLOGIE_KONTEXT:\n{terminology_context}\n\n"
                    "Pflicht: Pinpoints (Art./§ + Abs./Satz bzw. ECLI+Rn.), Terminologiekonflikte belegen. Nur JSON."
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
                    "(3) autoritative/kanonische Quellen, (4) Terminologiekonflikte/Belege, (5) Remedy/Hierarchy bei sprachlichen Kollisionen. "
                    "Gib kurze Kritik + Seed‑Queries."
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

# Backward compatibility
LanguageReviewer = AdvancedLanguageReviewer
