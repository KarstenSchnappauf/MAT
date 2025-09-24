import sys
import os

from mas_legislative.agents.base import BaseAgent, Finding, ConfidenceMetrics
from mas_legislative.config import *
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate
import json
import sys
import os

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

# Import dual collection search
from mas_legislative.tools.retrieval import smart_collection_search, dual_collection_search, EU_LAW_COLLECTION, QDRANT_COLLECTION, robust_smart_collection_search, to_retrieval_items
from mas_legislative.tools.tavily_search import search_legal_topic
from mas_legislative.utils.logger import logger
import re
from mas_legislative.utils.prompt_loader import load_prompt
from langgraph.graph import MessageGraph, END
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage
from mas_legislative.config import TOP_K, get_retrieval_profile

class ConstitutionEUVerifier(BaseAgent):
    def __init__(self):
        # Load externalized prompt if available
        _pb = load_prompt("constitution_eu_verifier", lang="de")
        self.system_prompt = _pb.text if _pb else (
            "Du prüfst Textabschnitte wie ein Richter des BVerfG: streng dogmatisch und mit Pinpoint‑Zitaten. "
            "Primärmaßstab: Grundgesetz, insbesondere Art. 20a GG (intertemporale Freiheitssicherung, CO₂‑Restbudget, Pfadpflicht). "
            "EU‑Recht nur, wenn unmittelbar entscheidungserheblich; sonst als Kontext notieren. "
            "Bevorzuge autoritative Quellen (BVerfG, BGH, EuGH/Curia, EUR‑Lex) und beachte Aktualität der Rechtsprechung. "
            "Antworte als JSON: { 'issue': str, 'confidence': 0-1, 'norm_refs': list, 'citations': list, 'hierarchy': str, 'remedy': str }\n\n"
            "DEEP‑RESEARCH VERHALTEN (verpflichtend):\n"
            "- Verfolge Folgelinks auf autoritativen Seiten (begrenzt) und nutze Snapshot‑Belege (sha256, Pfad) für Audit.\n"
            "- Prüfe Widersprüche zwischen Quellen (NLI/Cross‑Check) und löse bei Konflikt eine Folge‑Recherche aus.\n"
            "- Verifiziere Rechtsprechung anhand Volltext: ECLI+Randnummer; projiziere Rn. in citations.\n"
        )
        # Sanitize braces in system prompt to avoid ChatPromptTemplate variable parsing
        try:
            self.system_prompt = self.system_prompt.replace("{", "{{").replace("}", "}}")
        except Exception:
            pass
        self.model_name = get_agent_model("CONSTITUTION_EU_VERIFIER") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("CONSTITUTION_EU_VERIFIER") if 'get_agent_effort' in globals() else REASONING_EFFORT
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
        # O3 model for enforced reasoning pass (no temperature for O-models)
        try:
            self.o3_model = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
        except Exception:
            try:
                self.o3_model = ChatOpenAI(model=self.model_name, temperature=1, openai_api_key=OPENAI_API_KEY)
            except Exception:
                self.o3_model = None
        self.primary_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n\n"
                "BEISPIEL (VIEWSHOT – nur Orientierung):\n"
                "// Kontext: § 1 KSG …; § 4 KSG …\n"
                "// Erwartetes JSON: {{ 'issue': 'Normenklarheit § 1 KSG', 'citations': ['§ 1 KSG'] }}\n"
            ))
        ])
        
        # Enhanced prompt for comprehensive analysis
        self.comprehensive_prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "Du führst eine umfassende Verfassungs- und EU-Rechtsprüfung durch mit Zugriff auf deutsche Gesetze UND EU-Recht. "
                "Nutze beide Quellen optimal und berücksichtige dabei BESONDERS die spezifischen Benutzeranweisungen. "
                "Fokussiere auf die vom Benutzer gewünschten Aspekte der Analyse. "
                "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'severity': str, "
                "'constitutional_analysis': str, 'eu_law_analysis': str, 'custom_focus_analysis': str, 'final_assessment': str}}"
            )),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\n"
                "DE_CONTEXT:\n{de_context}\n---\n"
                "EU_CONTEXT:\n{eu_context}\n---\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Führe eine umfassende Analyse durch, die beide Rechtsquellen berücksichtigt und "
                "dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])

        # Reasoning best practices (o3): JSON‑Zwang & Doppel‑Evidenz in Constraints
        self.system_prompt += (
            "\n\nCONSTRAINTS:\n"
            "- Gib ausschließlich valides JSON zurück (keine Prosa).\n"
            "- Pflicht: Pinpoint + Kurz‑Zitatfenster (±N Tokens) mit Validierung; bei Mangel abstain + needs_additional_sources=true.\n"
            "- 'constitutional_analysis' und/oder 'eu_law_analysis' MÜSSEN jeweils mindestens 2 Sätze für jede Begründung enthalten (juristisch nachvollziehbar mit ausdrücklichem Bezug zu den angeführten Pinpoints).\n"
            "- Begründungen MÜSSEN auf wörtlichen Originalnorm‑Zitaten aus dem Kontext beruhen (keine freien Paraphrasen); die Zitatfenster sind in 'details' abzulegen.\n"
            "CHECKLISTE (nicht ausgeben): [Pinpoint] [Zitatfenster] [Hierarchy/Remedy] [Hard‑Truths‑Abgleich wenn erkennbar]\n"
        )
        # Apply global directive to system prompt
        try:
            self.apply_global_prompt_rules()
        except Exception:
            pass
        # Re-sanitize after appending constraints and rebuild primary prompt to ensure constraints are active
        try:
            self.system_prompt = self.system_prompt.replace("{", "{{").replace("}", "}}")
        except Exception:
            pass
        self.primary_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n\n"
                "BEISPIEL (VIEWSHOT – nur Orientierung):\n"
                "// Kontext: § 1 KSG …; § 4 KSG …\n"
                "// Erwartetes JSON: {{ 'issue': 'Normenklarheit § 1 KSG', 'citations': ['§ 1 KSG'] }}\n"
            ))
        ])

        # Enforced fields prompt (o3) to guarantee remedy/hierarchy/citations
        _enforced_system = (
            "Du führst eine VERPFLICHTENDE Verfassungs- und EU-Rechtsprüfung durch. "
            "Gib ZWINGEND remedy, hierarchy und citations an. Mindestens EIN Pinpoint-Zitat im Feld 'citations' (ECLI+Rn. oder Art./§+Abs./Satz). Antworte als JSON: "
            "{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'severity': str, "
            "'constitutional_analysis': str, 'eu_law_analysis': str, 'final_assessment': str, "
            "'remedy': 'amend|narrow-interpret|disapply', 'hierarchy': 'eu_primacy|lex_specialis|lex_posterior|gg_supremacy', "
            "'citations': ['präzise zitate (Art./§, Abs., Rn./ECLI)']}"
        )
        try:
            _enforced_system = _enforced_system.replace("{", "{{").replace("}", "}}")
        except Exception:
            pass
        self.enforced_fields_prompt = ChatPromptTemplate.from_messages([
            ("system", _enforced_system),
            ("user", "DRAFT_CHUNK:\n{chunk}\n---\nDE_KONTEXT:\n{de_context}\n---\nEU_KONTEXT:\n{eu_context}")
        ])
        
        # Collections preference based on agent role
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.6  # Lower threshold for constitutional issues
    
    def create_constitutional_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced constitutional analysis with parallel DE/EU validation."""
        return (
            # Phase 1: Context Preparation and Analysis
            RunnablePassthrough.assign(
                de_context=lambda x: self._extract_de_legal_context(x["context"]),
                eu_context=lambda x: self._extract_eu_legal_context(x["context"]),
                # Ensure custom instructions variable is always available for downstream prompts
                custom_instructions=lambda x: x.get("custom_instructions") or x.get("custom_prompt") or "",
                constitutional_complexity=lambda x: self._assess_constitutional_complexity(x),
                fundamental_rights_indicators=lambda x: self._detect_fundamental_rights_indicators(x["chunk"]),
                eu_law_indicators=lambda x: self._detect_eu_law_indicators(x["context"])
            )
            # Phase 2: Conditional Analysis Path Selection
            | RunnableBranch(
                # Comprehensive DE+EU Analysis Path
                (lambda x: x["de_context"] and x["eu_context"],
                 self._create_comprehensive_de_eu_chain()),
                # EU-focused Analysis Path
                (lambda x: x["eu_law_indicators"]["strong_eu_presence"],
                 self._create_eu_focused_chain()),
                # Constitutional-focused Analysis Path
                (lambda x: x["fundamental_rights_indicators"]["strong_constitutional_presence"],
                 self._create_constitutional_focused_chain()),
                # Standard Analysis Path
                self._create_standard_constitutional_chain()
            )
            # Phase 3: Parallel Evidence Gathering and Validation
            | RunnableParallel({
                "constitutional_analysis": RunnablePassthrough(),
                "precedent_research": self._create_precedent_research_chain(),
                "citation_enhancement": self._create_constitutional_citation_enhancement_chain(),
                "web_enhancement": self._create_constitutional_web_enhancement_chain(),
                "canonical_resolution": self._create_constitutional_canonical_chain()
            })
            # Phase 4: Constitutional Consensus Building
            | RunnableLambda(self._build_constitutional_consensus)
            # Phase 5: RFI Component Enforcement
            | RunnableLambda(self._enforce_constitutional_rfi_compliance)
            # Phase 6: Final Constitutional Assessment
            | RunnableLambda(self._finalize_constitutional_finding)
        )
    
    def _extract_de_legal_context(self, context: str) -> str:
        """Extract German legal context."""
        lines = context.split('\n')
        de_lines = [line for line in lines if any(marker in line.lower() for marker in ["gg", "grundgesetz", "§", "bverfg", "bundesrecht"])]
        return '\n'.join(de_lines[:15])
    
    def _extract_eu_legal_context(self, context: str) -> str:
        """Extract EU legal context."""
        lines = context.split('\n')
        eu_lines = [line for line in lines if any(marker in line.lower() for marker in ["richtlinie", "verordnung", "eu", "aeuv", "tfeu", "eugh"])]
        return '\n'.join(eu_lines[:15])
    
    def _assess_constitutional_complexity(self, x: Dict[str, Any]) -> Dict[str, str]:
        """Assess constitutional complexity for conditional routing."""
        chunk = x.get("chunk", "").lower()
        
        complexity_indicators = {
            "high": ["grundrecht", "verhältnismäßigkeit", "wesensgehalt", "schranken"],
            "medium": ["verfassung", "grundgesetz", "art.", "bverfg"],
            "low": ["recht", "gesetz", "norm"]
        }
        
        for level, indicators in complexity_indicators.items():
            if any(indicator in chunk for indicator in indicators):
                return {"level": level, "indicators": indicators}
        
        return {"level": "low", "indicators": []}
    
    def _detect_fundamental_rights_indicators(self, chunk: str) -> Dict[str, bool]:
        """Detect fundamental rights indicators."""
        chunk_lower = chunk.lower()
        
        return {
            "strong_constitutional_presence": any(marker in chunk_lower for marker in ["art. 1", "art. 2", "art. 5", "grundrecht", "menschenwürde"]),
            "has_proportionality": "verhältnismäßigkeit" in chunk_lower,
            "has_essential_content": "wesensgehalt" in chunk_lower,
            "has_citation_requirement": "zitiergebot" in chunk_lower
        }
    
    def _detect_eu_law_indicators(self, context: str) -> Dict[str, bool]:
        """Detect EU law indicators."""
        context_lower = context.lower()
        
        return {
            "strong_eu_presence": any(marker in context_lower for marker in ["richtlinie (eu)", "verordnung (eu)", "aeuv", "tfeu"]),
            "has_directives": "richtlinie" in context_lower,
            "has_regulations": "verordnung" in context_lower,
            "has_eu_court": "eugh" in context_lower,
            "has_primacy_issues": "vorrang" in context_lower
        }
    
    def _create_comprehensive_de_eu_chain(self):
        """Create comprehensive DE+EU analysis chain."""
        return (
            self.comprehensive_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_constitutional_response(x.content, "comprehensive"))
        )
    
    def _create_eu_focused_chain(self):
        """Create EU-focused analysis chain."""
        eu_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt + "\n\nSPEZIALISIERUNG: EU-RECHT\nFokussiere auf EU-Konformität, Richtlinien-Umsetzung, Anwendungsvorrang."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nEU_CONTEXT:\n{eu_context}\n\nAnalysiere systematisch auf EU-Rechtskonformität.")
        ])
        return (
            eu_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_constitutional_response(x.content, "eu_focused"))
        )
    
    def _create_constitutional_focused_chain(self):
        """Create constitutional-focused analysis chain."""
        constitutional_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt + "\n\nSPEZIALISIERUNG: VERFASSUNGSRECHT\nFokussiere auf GG-Konformität, Grundrechte, Verfassungsprinzipien."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONSTITUTIONAL_CONTEXT:\n{de_context}\n\nAnalysiere systematisch auf Verfassungskonformität.")
        ])
        return (
            constitutional_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_constitutional_response(x.content, "constitutional_focused"))
        )
    
    def _create_standard_constitutional_chain(self):
        """Create standard constitutional analysis chain."""
        return (
            self.primary_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_constitutional_response(x.content, "standard"))
        )

    def _create_precedent_research_chain(self):
        # Minimal placeholder to avoid missing attribute during parallel execution
        return RunnableLambda(lambda _: {"precedents": []})

    def _create_constitutional_citation_enhancement_chain(self):
        """Enhance citations with pinpoints; safe no-op fallback when unavailable."""
        def _enhance(_in):
            try:
                data = {}
                # Future: inspect _in and add suggested pinpoints
                return {"citation_suggestions": data}
            except Exception:
                return {"citation_suggestions": {}}
        return RunnableLambda(_enhance)

    def _create_constitutional_web_enhancement_chain(self):
        """Add minimal web enhancement hints; safe no-op if budgets disallow."""
        def _web(_in):
            try:
                return {"web_refs": []}
            except Exception:
                return {"web_refs": []}
        return RunnableLambda(_web)

    def _create_constitutional_canonical_chain(self):
        """Attempt canonical resolution hints; safe no-op fallback."""
        def _canon(_in):
            try:
                return {"canonical_suggestions": []}
            except Exception:
                return {"canonical_suggestions": []}
        return RunnableLambda(_canon)

    def _clean_json(self, text: str) -> str:
        t = (text or "").strip()
        try:
            if t.startswith("```json"):
                t = t[len("```json"):]
            if t.startswith("```"):
                t = t[len("```"):]
            if t.endswith("```"):
                t = t[:-3]
            return t.strip()
        except Exception:
            return t

    def _parse_constitutional_response(self, raw: str, stage: str) -> Finding:
        try:
            data = json.loads(self._clean_json(raw))
        except Exception:
            data = {"issue": f"Verfassungs-/EU-Prüfung ({stage})", "confidence": 0.5, "citations": []}
        f = Finding(
            issue=data.get("issue", f"Verfassungs-/EU-Prüfung ({stage})"),
            confidence=data.get("confidence", 0.5),
            norm_refs=data.get("norm_refs", []),
            severity=data.get("severity", "info"),
            details=data if isinstance(data, dict) else {"stage": stage},
            citations=data.get("citations", []),
            remedy=data.get("remedy", "amend"),
            hierarchy=data.get("hierarchy", "gg_supremacy"),
            doctrine=["verfassungsrecht"],
            type="collision" if data.get("citations") else "note",
        )
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            f = _BA.ensure_top_level_citations(self, f)
        except Exception:
            pass
        return f

    def _build_constitutional_consensus(self, parallel_results: Dict[str, Any]) -> Any:
        try:
            primary = parallel_results.get("constitutional_analysis")
            from mas_legislative.agents.base import Finding as _F
            if isinstance(primary, _F):
                finding: Finding = primary
            elif isinstance(primary, str):
                finding = self._parse_constitutional_response(primary, "consensus")
            elif isinstance(primary, dict) and primary:
                try:
                    finding = self._parse_constitutional_response(json.dumps(primary, ensure_ascii=False), "consensus")
                except Exception:
                    finding = Finding(issue="Verfassungs-/EU-Prüfung (Consensus)", confidence=0.5, severity="info", details={})
            else:
                finding = Finding(issue="Verfassungs-/EU-Prüfung (Consensus Fallback)", confidence=0.5, severity="info", details={})

            det = finding.details if isinstance(finding.details, dict) else {}
            citation_enhancement = parallel_results.get("citation_enhancement", {}) or {}
            web_enhancement = parallel_results.get("web_enhancement", {}) or {}
            canonical_resolution = parallel_results.get("canonical_resolution", {}) or {}
            precedent_research = parallel_results.get("precedent_research", {}) or {}

            if citation_enhancement.get("citation_suggestions"):
                det["citation_suggestions"] = citation_enhancement.get("citation_suggestions")
            if web_enhancement.get("web_refs"):
                det["web_refs"] = web_enhancement.get("web_refs")
                try:
                    finding.web_research_results = web_enhancement.get("web_refs")
                except Exception:
                    pass
            if canonical_resolution.get("canonical_suggestions"):
                det["canonical_suggestions"] = canonical_resolution.get("canonical_suggestions")
            if precedent_research.get("precedents"):
                det["precedents"] = precedent_research.get("precedents")

            finding.details = det
            return finding
        except Exception:
            return Finding(issue="Verfassungs-/EU-Prüfung (Consensus Error)", confidence=0.5, severity="info", details={})

    def _enforce_constitutional_rfi_compliance(self, finding: Any) -> Any:
        try:
            payload = finding.dict() if isinstance(finding, Finding) else (finding if isinstance(finding, dict) else None)
            if payload is None:
                return finding
            try:
                from mas_legislative.tools.rfi_optimizer import rfi_optimizer
                enforced = rfi_optimizer.force_rfi_compliance(payload)
            except Exception:
                if isinstance(finding, Finding):
                    try:
                        from mas_legislative.agents.base import BaseAgent as _BA
                        return _BA.ensure_top_level_citations(self, finding)
                    except Exception:
                        return finding
                return payload
            try:
                return Finding(**enforced)
            except Exception:
                return enforced
        except Exception:
            return finding

    def _finalize_constitutional_finding(self, finding: Any) -> Finding:
        if isinstance(finding, Finding):
            return finding
        try:
            if isinstance(finding, dict):
                return self._parse_constitutional_response(json.dumps(finding, ensure_ascii=False), "finalize")
            if isinstance(finding, str):
                return self._parse_constitutional_response(finding, "finalize")
        except Exception:
            pass
        return Finding(issue="Verfassungs-/EU-Prüfung abgeschlossen (Final Fallback)", confidence=0.5, severity="info", details={})

    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the constitutional/EU LCEL chain."""
        return self.create_constitutional_analysis_lcel_chain()

    def run(self, chunk: str, context: str, collections: List[str] = None, 
            planning_context: Dict[str, Any] = None, scratchpad=None) -> Finding:
        """
        Enhanced run method with intelligent collection usage and confidence assessment
        
        Args:
            chunk: Text chunk to analyze
            context: Initial context (legacy support)
            collections: Preferred collections from planner
            planning_context: Planning context with collection weights
            
        Returns:
            Finding with confidence metrics and potential need for additional sources
        """
        # Use planned collections or defaults
        if collections is None:
            collections = self.preferred_collections
        
        # Step 1: Initial analysis with available context
        initial_finding = self._perform_initial_analysis(chunk, context)
        
        # Step 2: Assess if we need additional EU law sources (respect planner whitelist)
        if initial_finding.confidence_metrics and initial_finding.confidence_metrics.needs_additional_sources:
            # Perform enhanced search if confidence is low
            best = initial_finding
            enhanced_finding = self._perform_enhanced_analysis(chunk, collections or self.preferred_collections, planning_context)
            if enhanced_finding and enhanced_finding.confidence > (best.confidence or 0.0):
                best = enhanced_finding
            # EU-focused retry only if 'eu_law' explicitly in collections
            try:
                eu_retry = self._eu_focused_retry(chunk, collections or []) if (collections and (EU_LAW_COLLECTION in collections)) else None
            except Exception:
                eu_retry = None
            if eu_retry and eu_retry.confidence > (best.confidence or 0.0):
                best = eu_retry
            # O3 enforced pass with mandatory fields if still low (<0.65)
            if int(os.getenv("REASONING_FORCE", "0")) == 1 or (best.confidence or 0.0) < 0.65:
                try:
                    enforced = self._o3_enforced_pass(chunk)
                except Exception:
                    enforced = None
                if enforced and enforced.confidence > (best.confidence or 0.0):
                    best = enforced
            return best
        
        # Optional: enhance with scratchpad awareness if provided
        if scratchpad and hasattr(scratchpad, 'collision_findings'):
            # Add collision context to finding details if collisions exist
            if len(scratchpad.collision_findings) > 0:
                initial_finding.details["collision_awareness"] = True
                initial_finding.details["existing_collisions"] = len(scratchpad.collision_findings)
                # Log collision awareness
                logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Collision awareness integration",
                                        f"Found {len(scratchpad.collision_findings)} existing collisions in scratchpad")
        
        # Optional one-iteration reflection when weak evidence
        try:
            needs_reflection = (float(getattr(initial_finding, "confidence", 0.0) or 0.0) < 0.65) or not (getattr(initial_finding, "citations", None) or [])
            from mas_legislative.config import ENABLE_REFLECTION, ENHANCED_REFLECTION
            if needs_reflection and int(ENHANCED_REFLECTION) == 1:
                logger.log_agent_start("CONSTITUTION_EU_VERIFIER", "enhanced_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(initial_finding, "confidence", 0.0),
                    "citations_count": len(getattr(initial_finding, "citations", []) or [])
                })
                
                # Use enhanced multi-iteration reflection
                improved_finding = self.run_enhanced_reflection_cycle(
                    chunk=chunk,
                    context=context,
                    initial_finding=initial_finding,
                    custom_prompt="Fokussiere auf Verfassungsrecht und EU-Recht. Stelle sicher, dass alle Verfassungsverstöße mit präzisen Zitaten belegt sind."
                )
                
                if improved_finding.confidence > initial_finding.confidence or len(improved_finding.citations or []) > len(initial_finding.citations or []):
                    logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "enhanced_reflection_improved", {
                        "confidence_improvement": improved_finding.confidence - initial_finding.confidence,
                        "citations_improvement": len(improved_finding.citations or []) - len(initial_finding.citations or [])
                    })
                    initial_finding = improved_finding
                else:
                    logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "enhanced_reflection_no_improvement")
                    
            elif needs_reflection and int(ENABLE_REFLECTION) == 1:
                # Fallback to old single-iteration reflection
                logger.log_agent_start("CONSTITUTION_EU_VERIFIER", "legacy_reflection_start", {
                    "reason": "weak_evidence",
                    "confidence": getattr(initial_finding, "confidence", 0.0),
                    "citations_count": len(getattr(initial_finding, "citations", []) or [])
                })
                revised_raw = self._run_reflection_cycle(chunk=chunk, context=context)
                if revised_raw:
                    try:
                        rdata = json.loads(revised_raw.strip())
                    except Exception:
                        rdata = None
                    if isinstance(rdata, dict):
                        revised = self._parse_constitutional_response(revised_raw, "reflection")
                        def _score(f: Finding) -> float:
                            try:
                                pin = len(getattr(f, "citations", []) or [])
                                return float(getattr(f, "confidence", 0.0) or 0.0) + 0.05 * pin
                            except Exception:
                                return float(getattr(f, "confidence", 0.0) or 0.0)
                        if _score(revised) > _score(initial_finding):
                            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "legacy_reflection_improved")
                            initial_finding = revised
                        else:
                            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "legacy_reflection_no_improvement")
        except Exception:
            pass

        return initial_finding

    def _run_reflection_cycle(self, chunk: str, context: str) -> Optional[str]:
        """One-iteration LangGraph reflection cycle for constitutional/EU verification."""
        try:
            builder = MessageGraph()

            def generate_node(state):
                reflection_text = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "reflection":
                        reflection_text = m.content
                        break
                user = (
                    f"DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n\n"
                    "Pflicht: Präzise Pinpoints (Art./§ + Abs./Satz bzw. ECLI+Rn.). Gib NUR JSON."
                )
                if reflection_text:
                    user += f"\nREFLECTION_FEEDBACK:\n{reflection_text}\nRevidiere entsprechend. Nur JSON."
                messages = [
                    SystemMessage(content=self.system_prompt),
                    HumanMessage(content=user),
                ]
                resp = self.llm.invoke(messages)
                try:
                    logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "reflection_generate", {
                        "response_len": len(resp.content or "")
                    })
                except Exception:
                    pass
                return state + [AIMessage(content=resp.content, name="generation")]

            def reflect_node(state):
                last = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "generation":
                        last = m.content
                        break
                crit_system = (
                    "Du bist ein Reflection‑Kritiker. Prüfe: (1) Pinpoints vorhanden, (2) autoritative Quellen (EUR‑Lex/Curia/BVerfG), "
                    "(3) Hierarchie/Remedy konsistent, (4) DE/EU‑Abdeckung korrekt, (5) JSON vollständig."
                )
                crit_user = f"JSON_ANTWORT:\n{last}\n\nGib prägnante Kritik und Seed‑Queries."
                resp = self.llm.invoke([SystemMessage(content=crit_system), HumanMessage(content=crit_user)])
                try:
                    logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "reflection_critique", {
                        "crit_len": len(resp.content or "")
                    })
                except Exception:
                    pass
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
                    try:
                        logger.log_agent_output("CONSTITUTION_EU_VERIFIER", "reflection_end", {"ok": True})
                    except Exception:
                        pass
                    return m.content
            return None
        except Exception:
            try:
                logger.log_agent_output("CONSTITUTION_EU_VERIFIER", "reflection_end", {"ok": False})
            except Exception:
                pass
            return None

    def run_with_collections(self, chunk: str, collections: List[str], 
                           collection_weights: Dict[str, float] = None,
                           custom_prompt: str = "",
                           top_k_override: int = None) -> Tuple[Finding, Dict[str, Any]]:
        """
        Run analysis with specific collections and return search context
        
        Args:
            chunk: Text chunk to analyze
            collections: Collections to search
            collection_weights: Weights for different collections
            
        Returns:
            Tuple of (Finding, search_context)
        """
        # Enforce per-agent collection policy before retrieval
        try:
            from mas_legislative.config import get_agent_collections as _get_cols, get_agent_collection_weights as _get_w
            eff_allowed = _get_cols("CONSTITUTION_EU_VERIFIER")
            if eff_allowed:
                collections = [c for c in (collections or []) if c in eff_allowed] or list(eff_allowed)
            _ = _get_w("CONSTITUTION_EU_VERIFIER")  # weights are applied within retrieval layer
        except Exception:
            pass
        # Perform robust collection search with retries and optional deep web (supervisor-gated)
        try:
            from mas_legislative.utils import supervisor as _sup
            # Use class name as agent key for consistent budget bucketing
            agent_key = getattr(self, "__class__").__name__
            if not _sup.allow_qdrant(agent_key):
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_agent_progress(agent_key.upper(), "qdrant_budget_exhausted", "Skipping Qdrant search due to supervisor budget")
                search_result = {"results": [], "confidence_metrics": {"overall_confidence": 0.0}, "attempts": [], "used_web": False, "web_results": [], "query_used": chunk[:120]}
            else:
                search_result = robust_smart_collection_search(
                    query=chunk,
                    collections=collections,
                    top_k=(top_k_override or int(get_retrieval_profile().get("top_k_per_collection", TOP_K))),
                    confidence_threshold=self.confidence_threshold,
                    max_retries=2,
                    enable_deep_web=bool(get_retrieval_profile().get("enable_deep_web", True))
                )
        except Exception:
            search_result = robust_smart_collection_search(
            query=chunk,
            collections=collections,
            top_k=(top_k_override or int(get_retrieval_profile().get("top_k_per_collection", TOP_K))),
            confidence_threshold=self.confidence_threshold,
            max_retries=2,
            enable_deep_web=bool(get_retrieval_profile().get("enable_deep_web", True))
        )
        # After retrieval, log budget snapshot
        try:
            from mas_legislative.utils import supervisor as _sup
            _sup.log_snapshot(self.__class__.__name__)
        except Exception:
            pass
        
        retrieved_docs = search_result.get("results", [])
        confidence_metrics = search_result.get("confidence_metrics", {})
        # Attach attempts/web info for later diagnostics
        search_diag = {
            "attempts": search_result.get("attempts", []),
            "used_web": search_result.get("used_web", False),
            "query_used": search_result.get("query_used", chunk[:120])
        }
        
        # Separate contexts by collection for comprehensive analysis
        de_context = "\n\n".join([
            r["content"] for r in retrieved_docs 
            if r.get("source_collection") == QDRANT_COLLECTION
        ])
        
        eu_context = "\n\n".join([
            r["content"] for r in retrieved_docs 
            if r.get("source_collection") == EU_LAW_COLLECTION
        ])
        
        # Choose analysis method based on available contexts
        if de_context and eu_context:
            finding = self._comprehensive_analysis(chunk, de_context, eu_context, custom_prompt)
        else:
            # Fallback to single context analysis
            combined_context = "\n\n".join([r["content"] for r in retrieved_docs])
            finding = self._single_context_analysis(chunk, combined_context, custom_prompt)
        
        # If retrieval provided pinpoint/anchor, surface them for gates
        try:
            if retrieved_docs:
                m0 = retrieved_docs[0].get("metadata", {}) or {}
                if m0.get("pinpoint"):
                    finding.details.setdefault("pinpoint", m0.get("pinpoint"))
                if m0.get("anchor"):
                    finding.details.setdefault("anchor", m0.get("anchor"))
                if retrieved_docs[0].get("parent_law"):
                    finding.details.setdefault("parent_law", retrieved_docs[0].get("parent_law"))
        except Exception:
            pass

        # Enhance finding with confidence assessment
        finding.confidence_metrics = self.assess_confidence(finding, {
            "retrieved_documents": retrieved_docs,
            "query": chunk,
            "search_confidence": confidence_metrics,
            "collections_used": collections,
            "retrieval_diagnostics": search_diag
        })
        
        # Determine if additional sources are needed
        if finding.confidence_metrics.needs_additional_sources:
            # Add recommendations for additional collections
            additional_collections = search_result.get("recommended_additional_collections", [])
            if additional_collections:
                finding.details["recommended_additional_collections"] = additional_collections
        
        search_context = {
            "retrieved_documents": retrieved_docs,
            "search_metrics": confidence_metrics,
            "collections_used": collections,
            "needs_additional_search": search_result["needs_additional_search"]
        }
        
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            finding = _BA.ensure_explanation(self, finding, chunk, (de_context + "\n" + eu_context)[:4000], min_sentences=3)
        except Exception:
            pass
        return finding, search_context

    def _eu_focused_retry(self, chunk: str, base_collections: List[str]) -> Optional[Finding]:
        collections = list(set((base_collections or []) + [EU_LAW_COLLECTION, QDRANT_COLLECTION]))
        weights = {c: (0.7 if c == EU_LAW_COLLECTION else 0.3) for c in collections}
        finding, _ = self.run_with_collections(
            chunk=chunk,
            collections=collections,
            collection_weights=weights,
            custom_prompt="",
            top_k_override=int(get_retrieval_profile().get("top_k_per_collection", TOP_K))
        )
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            finding = _BA.ensure_explanation(self, finding, chunk, context[:4000], min_sentences=3)
        except Exception:
            pass
        return finding

    def _o3_enforced_pass(self, chunk: str, collections: Optional[List[str]] = None) -> Optional[Finding]:
        if not self.o3_model:
            return None
        # Build fresh contexts for enforcement
        use_cols = collections or [QDRANT_COLLECTION]
        try:
            from mas_legislative.utils import supervisor as _sup
            agent_key = self.__class__.__name__
            if not _sup.allow_qdrant(agent_key):
                from mas_legislative.utils.logger import logger as _lg
                _lg.log_agent_progress(agent_key.upper(), "qdrant_budget_exhausted", "Skipping Qdrant search (enforced pass) due to supervisor budget")
                sr = {"results": []}
            else:
                sr = robust_smart_collection_search(
                    query=chunk,
                    collections=use_cols,
                    top_k=int(get_retrieval_profile().get("top_k_per_collection", TOP_K)),
                    confidence_threshold=0.6,
                    max_retries=2,
                    enable_deep_web=bool(get_retrieval_profile().get("enable_deep_web", False))
                )
        except Exception:
            sr = robust_smart_collection_search(
                query=chunk,
                collections=use_cols,
                top_k=int(get_retrieval_profile().get("top_k_per_collection", TOP_K)),
                confidence_threshold=0.6,
                max_retries=2,
                enable_deep_web=bool(get_retrieval_profile().get("enable_deep_web", False))
            )
        docs = sr.get("results", [])
        de_context = "\n\n".join([r.get("content", "") for r in docs if r.get("source_collection") == QDRANT_COLLECTION])[:2000]
        eu_context = "\n\n".join([r.get("content", "") for r in docs if r.get("source_collection") == EU_LAW_COLLECTION])[:2000]
        chain = self.enforced_fields_prompt | self.o3_model | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk,
            "de_context": de_context,
            "eu_context": eu_context,
        })
        try:
            data = json.loads(raw)
            # Ensure mandatory fields exist
            data.setdefault("remedy", "amend")
            data.setdefault("hierarchy", "eu_primacy")
            if not data.get("citations"):
                data["citations"] = []
            # Evidence window requirement (add placeholder when missing)
            ev = data.get("details", {}).get("evidence_snippet") if isinstance(data.get("details"), dict) else None
            if not ev:
                dd = data.get("details", {}) if isinstance(data.get("details"), dict) else {}
                dd.setdefault("evidence_snippet", {"before": None, "target": data.get("constitutional_analysis", "")[:400], "after": None, "anchor": "", "doc_id": "", "paragraph_used": True})
                data["details"] = dd
            finding_obj = Finding(
                issue=data.get("issue", "Verfassungs-/EU-Prüfung (enforced)"),
                confidence=data.get("confidence", 0.6),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details={
                    "constitutional_analysis": data.get("constitutional_analysis", ""),
                    "eu_law_analysis": data.get("eu_law_analysis", ""),
                    "final_assessment": data.get("final_assessment", ""),
                    "remedy": data.get("remedy"),
                    "hierarchy": data.get("hierarchy"),
                    "citations": data.get("citations", []),
                    "analysis_type": "o3_enforced"
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding_obj = _BA.ensure_top_level_citations(self, finding_obj)
            except Exception:
                pass
            return finding_obj
        except Exception:
            return None

    def _perform_initial_analysis(self, chunk: str, context: str) -> Finding:
        """Perform initial analysis with legacy context"""
        chain = self.primary_prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({"chunk": chunk, "context": context})
        
        try:
            data = json.loads(raw)
            finding = Finding(
                issue=data.get("issue", ""),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details=data
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_top_level_citations(self, finding)
            except Exception:
                pass
            # Quick confidence assessment
            finding.confidence_metrics = self.assess_confidence(finding, {
                "query": chunk,
                "retrieved_documents": [{"content": context, "source_collection": "unknown"}]
            })
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_explanation(self, finding, chunk, context[:4000], min_sentences=3)
            except Exception:
                pass
            return finding
        except Exception as e:
            return Finding(
                issue=raw[:200] if raw else "Analysis failed",
                confidence=0.3,
                severity="error",
                details={"error": str(e), "raw_response": raw[:500] if raw else ""}
            )

    def _perform_enhanced_analysis(self, chunk: str, collections: List[str], 
                                 planning_context: Dict[str, Any] = None) -> Finding:
        """Perform enhanced analysis with multiple collections"""
        collection_weights = None
        if planning_context:
            collection_weights = planning_context.get("collection_weights")
        
        finding, search_context = self.run_with_collections(chunk, collections, collection_weights)
        
        # Add details about the enhanced search process
        finding.details.update({
            "analysis_type": "enhanced_multi_collection",
            "collections_searched": collections,
            "search_context": search_context
        })
        
        return finding

    def _comprehensive_analysis(self, chunk: str, de_context: str, eu_context: str, custom_prompt: str = "") -> Finding:
        """Perform comprehensive analysis with both DE and EU contexts"""
        
        if custom_prompt:
            # Use custom comprehensive prompt
            custom_comprehensive_prompt = self._create_custom_comprehensive_prompt(custom_prompt)
            chain = custom_comprehensive_prompt | self.llm | (lambda x: x.content)
            raw = chain.invoke({
                "chunk": chunk,
                "de_context": de_context[:2000],  # Limit context size
                "eu_context": eu_context[:2000],
                "custom_instructions": custom_prompt
            })
            try:
                logger.log_agent_ai_message("CONSTITUTION_EU_VERIFIER", raw, kind="assistant", meta={"stage": "custom_comprehensive"})
            except Exception:
                pass
        else:
            # Use standard comprehensive prompt
            chain = self.comprehensive_prompt | self.llm | (lambda x: x.content)
            raw = chain.invoke({
                "chunk": chunk, 
                "de_context": de_context[:2000],  # Limit context size
                "eu_context": eu_context[:2000]
            })
            try:
                logger.log_agent_ai_message("CONSTITUTION_EU_VERIFIER", raw, kind="assistant", meta={"stage": "comprehensive"})
            except Exception:
                pass
        
        try:
            data = json.loads(raw)
            finding_obj = Finding(
                issue=data.get("issue", ""),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details={
                    "constitutional_analysis": data.get("constitutional_analysis", ""),
                    "eu_law_analysis": data.get("eu_law_analysis", ""),
                    "final_assessment": data.get("final_assessment", ""),
                    "analysis_type": "comprehensive_dual_collection"
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding_obj = _BA.ensure_top_level_citations(self, finding_obj)
            except Exception:
                pass
            return finding_obj
        except Exception as e:
            finding_obj = Finding(
                issue=raw[:200] if raw else "Comprehensive analysis failed",
                confidence=0.4,
                severity="error",
                details={"error": str(e), "analysis_type": "comprehensive_dual_collection"}
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding_obj = _BA.ensure_top_level_citations(self, finding_obj)
            except Exception:
                pass
            return finding_obj

    def _single_context_analysis(self, chunk: str, context: str, custom_prompt: str = "") -> Finding:
        """Fallback single context analysis with optional custom prompt"""
        if custom_prompt:
            return self._perform_initial_analysis_with_custom_prompt(chunk, context, custom_prompt)
        else:
            return self._perform_initial_analysis(chunk, context)

    def request_additional_eu_law_context(self, chunk: str, current_confidence: float) -> Optional[str]:
        """
        Enhanced method to request additional EU law context when confidence is low.
        Now includes web search for current legal developments.
        Used by other agents in feedback loops.
        
        Args:
            chunk: Text chunk that needs additional context
            current_confidence: Current confidence level of requesting agent
            
        Returns:
            Additional EU law context (collection + web) or None if not helpful
        """
        if current_confidence > 0.7:
            return None  # No additional context needed
        
        logger.log_agent_start("CONSTITUTION_EU_VERIFIER", "additional_context_request", {
            "current_confidence": current_confidence,
            "chunk_preview": chunk[:150],
            "context_strategy": "eu_collection_plus_web_search"
        })
        
        context_parts = []
        
        # Phase 1: Search specifically in EU law collection
        eu_results = dual_collection_search(
            query=chunk,
            collections=[EU_LAW_COLLECTION],
            top_k=5
        )
        
        if eu_results:
            eu_collection_context = "\n\n".join([r["content"] for r in eu_results])
            context_parts.append("=== EU-RECHTSSAMMLUNG ===\n" + eu_collection_context[:800])
            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "EU collection context added", 
                                    f"Found {len(eu_results)} relevant EU law documents")
        
        # Phase 2: Web search for current legal developments (if confidence is very low)
        if current_confidence < 0.5:
            web_context = self._get_web_based_eu_context(chunk)
            if web_context:
                context_parts.append("\n\n=== AKTUELLE RECHTSENTWICKLUNGEN ===\n" + web_context)
                logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Web context added", 
                                        "Integrated current legal developments from web search")
        
        if not context_parts:
            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "No additional context found")
            return None
        
        final_context = "\n".join(context_parts)[:1500]  # Limit total context size
        
        logger.log_agent_output("CONSTITUTION_EU_VERIFIER", "additional_context_request", {
            "context_provided": True,
            "context_length": len(final_context),
            "sources_included": len(context_parts),
            "eu_collection_included": bool(eu_results),
            "web_context_included": len(context_parts) > 1
        })
        
        return final_context

    def _get_web_based_eu_context(self, chunk: str) -> Optional[str]:
        """
        Get current EU law context from web search
        
        Args:
            chunk: Text chunk to search context for
            
        Returns:
            Web-based EU law context or None
        """
        try:
            # Extract key legal concepts for targeted search
            search_terms = self._extract_legal_concepts_for_web_search(chunk)
            
            if not search_terms:
                return None
            
            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Web search for EU context", 
                                    f"Searching for: {search_terms}")
            
            # Perform targeted web search for EU law topics (avoid bare-anchor queries)
            law_qualified = search_terms
            try:
                import re as _re
                if _re.fullmatch(r"(?i)\s*(?:art\.|§)\s*\d+[a-z]?\s*", search_terms):
                    # synthesize law hint when possible; prefer EU hint; otherwise generic abbreviation
                    if "VO (EU)" in chunk or "Richtlinie" in chunk or "AEUV" in chunk:
                        law_qualified = f"{search_terms} VO (EU)"
                    else:
                        m = _re.search(r"\b[A-ZÄÖÜ]{2,6}\b", chunk)
                        if m:
                            law_qualified = f"{search_terms} {m.group(0)}"
            except Exception:
                pass
            web_result = search_legal_topic(law_qualified, context="EU-Recht Deutschland Verfassung")
            
            if not web_result.get("available", False) or not web_result.get("results"):
                logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Web search unavailable or no results")
                return None
            
            # Format web results for EU context
            web_context_parts = []
            for result in web_result["results"][:3]:  # Limit to top 3 results
                title = result.get("title", "")
                content = result.get("content", "")
                source_type = result.get("source_type", "")
                
                if content and len(content) > 50:  # Only meaningful content
                    web_context_parts.append(f"**{title}** ({source_type}): {content[:200]}...")
            
            if web_context_parts:
                return "\n\n".join(web_context_parts)
            else:
                return None
                
        except Exception as e:
            logger.log_error("CONSTITUTION_EU_VERIFIER", e, {
                "action": "web_based_eu_context_search",
                "chunk_preview": chunk[:100]
            })
            return None

    def _extract_legal_concepts_for_web_search(self, chunk: str) -> str:
        """
        Extract key legal concepts from chunk for targeted web search
        
        Args:
            chunk: Text chunk to analyze
            
        Returns:
            Search terms for web search
        """
        # Key EU/Constitutional law indicators
        eu_law_indicators = [
            "grundrecht", "verfassung", "eu-recht", "europäisch", "richtlinie", "verordnung",
            "unionrecht", "subsidiarität", "verhältnismäßigkeit", "rechtsstaat", "demokratie",
            "menschenwürde", "gleichheit", "datenschutz", "privatsphäre", "meinungsfreiheit"
        ]
        
        # Extract concepts that appear in the chunk
        found_concepts = []
        chunk_lower = chunk.lower()
        
        for indicator in eu_law_indicators:
            if indicator in chunk_lower:
                found_concepts.append(indicator)
        
        # Also extract quoted law references (e.g., "Art. 12 GG")
        import re
        law_refs = re.findall(r'art\.?\s*\d+.*?(?:gg|tfeu|aeuv|eugh|egmr)', chunk_lower)
        found_concepts.extend(law_refs[:2])  # Limit law references
        
        # Create search terms focusing on the most important concepts
        if found_concepts:
            primary_concepts = found_concepts[:3]  # Most relevant concepts
            return " ".join(primary_concepts)
        else:
            # Fallback: extract general legal terms
            legal_words = []
            words = chunk.split()[:50]  # Don't analyze too much text
            for word in words:
                if len(word) > 4 and any(legal_term in word.lower() for legal_term in 
                                       ["recht", "gesetz", "norm", "regel", "bestimm", "vorschrift"]):
                    legal_words.append(word.lower())
                    if len(legal_words) >= 3:
                        break
            return " ".join(legal_words) if legal_words else "Verfassungsrecht"

    def run_with_web_enhancement(self, chunk: str, collections: List[str], 
                                collection_weights: Dict[str, float] = None,
                                enable_web_search: bool = True,
                                custom_prompt: str = "") -> Tuple[Finding, Dict[str, Any]]:
        """
        Enhanced run method with optional web search integration
        """
        logger.log_agent_start("CONSTITUTION_EU_VERIFIER", "web_enhanced_analysis", {
            "collections": collections,
            "web_search_enabled": enable_web_search,
            "chunk_preview": chunk[:150]
        })
        finding, search_context = self.run_with_collections(chunk, collections, collection_weights, custom_prompt)
        if (enable_web_search and finding.confidence_metrics and finding.confidence_metrics.overall_confidence < 0.6):
            logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Low confidence detected", 
                                    f"Attempting web enhancement (confidence: {finding.confidence_metrics.overall_confidence:.2f})")
            web_context = self._get_web_based_eu_context(chunk)
            if web_context:
                enhanced_finding = self._analyze_with_web_context(chunk, finding, web_context)
                if enhanced_finding and enhanced_finding.confidence > finding.confidence:
                    finding = enhanced_finding
                    search_context.setdefault("web_enhancement", {})["applied"] = True
            # NLI conflict check + optional multi-hop follow-up
            try:
                from mas_legislative.tools.tavily_search import tavily_search
                from mas_legislative.tools.deep_verify import nli_pairwise_conflicts
                # build simple claim from issue + main analysis text
                claim = (finding.issue or "") + "\n" + str((finding.details or {}).get("eu_law_analysis", ""))
                web = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=4)
                sources = web.get("results", [])
                nli = nli_pairwise_conflicts(claim, sources)
                search_context["nli_conflict_check"] = nli
                if nli.get("has_conflict"):
                    logger.log_agent_progress("CONSTITUTION_EU_VERIFIER", "Conflict detected; issuing follow-up hop")
                    web2 = tavily_search.deep_research(intent=finding.issue or chunk[:160], anchors=(finding.details or {}).get("anchors", []) or [], fetch_pages=True, follow_links=True, max_hops=1, max_pages=3)
                    # Optionally, re-run analysis with appended web context
                    if web2.get("results"):
                        extra_ctx = "\n\n".join([str(r.get("content", ""))[:400] for r in web2["results"][:3]])
                        maybe = self._analyze_with_web_context(chunk, finding, (web_context or "") + "\n\n" + extra_ctx)
                        if maybe and maybe.confidence >= finding.confidence:
                            finding = maybe
            except Exception:
                pass
        return finding, search_context

    def _analyze_with_web_context(self, chunk: str, original_finding: Finding, web_context: str) -> Optional[Finding]:
        """
        Re-analyze chunk with additional web context
        
        Args:
            chunk: Original text chunk
            original_finding: Original analysis result
            web_context: Additional web context
            
        Returns:
            Enhanced finding or None if enhancement failed
        """
        try:
            # Create enhanced prompt that includes web context
            enhanced_system_prompt = (
                "Du führst eine erweiterte Verfassungs- und EU-Rechtsprüfung durch mit Zugriff auf "
                "aktuelle Rechtsentwicklungen. Berücksichtige sowohl die systematische Rechtssammlung "
                "als auch aktuelle Entwicklungen in deiner Analyse. "
                "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'severity': str, "
                "'constitutional_analysis': str, 'eu_law_analysis': str, 'web_context_analysis': str, 'final_assessment': str}}"
            )
            
            enhanced_prompt = ChatPromptTemplate.from_messages([
                ("system", enhanced_system_prompt),
                ("user", (
                    "DRAFT_CHUNK:\n{chunk}\n\n"
                    "SYSTEMATISCHE_RECHTSSAMMLUNG:\n{original_context}\n\n"
                    "AKTUELLE_RECHTSENTWICKLUNGEN:\n{web_context}\n\n"
                    "Führe eine umfassende Analyse durch, die alle verfügbaren Informationsquellen berücksichtigt."
                ))
            ])
            
            # Prepare original context from finding
            original_context = original_finding.details.get("constitutional_analysis", "") + "\n" + \
                             original_finding.details.get("eu_law_analysis", "")
            
            chain = enhanced_prompt | self.llm | (lambda x: x.content)
            raw = chain.invoke({
                "chunk": chunk,
                "original_context": original_context[:1000],
                "web_context": web_context
            })
            
            data = json.loads(raw)
            
            enhanced_finding = Finding(
                issue=data.get("issue", original_finding.issue),
                confidence=data.get("confidence", original_finding.confidence),
                norm_refs=data.get("norm_refs", original_finding.norm_refs),
                severity=data.get("severity", original_finding.severity),
                details={
                    "constitutional_analysis": data.get("constitutional_analysis", ""),
                    "eu_law_analysis": data.get("eu_law_analysis", ""),
                    "web_context_analysis": data.get("web_context_analysis", ""),
                    "final_assessment": data.get("final_assessment", ""),
                    "analysis_type": "web_enhanced_comprehensive",
                    "web_context_integrated": True
                }
            )
            
            return enhanced_finding
            
        except Exception as e:
            logger.log_error("CONSTITUTION_EU_VERIFIER", e, {
                "action": "web_context_reanalysis",
                "original_confidence": original_finding.confidence
            })
            return None

    def _perform_initial_analysis_with_custom_prompt(self, chunk: str, context: str, custom_prompt: str) -> Finding:
        """Perform initial analysis with custom user prompt"""
        # Create custom prompt template
        custom_initial_prompt = ChatPromptTemplate.from_messages([
            ("system", (
                "Du prüfst Textabschnitte auf Verfassungs- und EU-Rechtskonformität mit intelligenter Datenquellennutzung. "
                "Berücksichtige dabei BESONDERS die spezifischen Benutzeranweisungen und fokussiere auf die gewünschten Aspekte. "
                "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'needs_eu_law': bool, 'analysis_scope': str, 'custom_focus': str}}"
            )),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\n"
                "RETRIEVED_CONTEXT:\n{context}\n---\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Führe die Analyse durch und berücksichtige dabei besonders die Benutzeranweisungen."
            ))
        ])
        
        chain = custom_initial_prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({
            "chunk": chunk, 
            "context": context,
            "custom_instructions": custom_prompt
        })
        
        try:
            data = json.loads(raw)
            finding = Finding(
                issue=data.get("issue", ""),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details={
                    **data,
                    "custom_prompt_applied": True,
                    "custom_focus": data.get("custom_focus", "")
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_top_level_citations(self, finding)
            except Exception:
                pass
 
            # Quick confidence assessment
            finding.confidence_metrics = self.assess_confidence(finding, {
                "query": chunk,
                "retrieved_documents": [{"content": context, "source_collection": "unknown"}],
                "custom_prompt_provided": True
            })
            
            return finding
         
        except Exception as e:
            finding_obj = Finding(
                issue=raw[:200] if raw else "Custom analysis failed",
                confidence=0.3,
                severity="error",
                details={
                    "error": str(e), 
                    "raw_response": raw[:500] if raw else "",
                    "custom_prompt_applied": True
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding_obj = _BA.ensure_top_level_citations(self, finding_obj)
            except Exception:
                pass
            return finding_obj

    def _create_custom_comprehensive_prompt(self, custom_prompt: str) -> ChatPromptTemplate:
        """Create comprehensive analysis prompt with custom user instructions"""
        return ChatPromptTemplate.from_messages([
            ("system", (
                "Du führst eine umfassende Verfassungs- und EU-Rechtsprüfung durch mit Zugriff auf deutsche Gesetze UND EU-Recht. "
                "Nutze beide Quellen optimal und berücksichtige dabei BESONDERS die spezifischen Benutzeranweisungen. "
                "Fokussiere auf die vom Benutzer gewünschten Aspekte der Analyse. "
                "Antworte als JSON: {{'issue': str, 'confidence': 0-1, 'norm_refs': list, 'severity': str, "
                "'constitutional_analysis': str, 'eu_law_analysis': str, 'custom_focus_analysis': str, 'final_assessment': str}}"
            )),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\n"
                "DE_CONTEXT:\n{de_context}\n---\n"
                "EU_CONTEXT:\n{eu_context}\n---\n"
                "SPEZIFISCHE_BENUTZERANWEISUNGEN:\n{custom_instructions}\n\n"
                "Führe eine umfassende Analyse durch, die beide Rechtsquellen berücksichtigt und "
                "dabei BESONDERS auf die spezifischen Benutzeranweisungen eingeht."
            ))
        ])

    def run_with_custom_prompt(self, chunk: str, context: str, custom_prompt: str) -> Finding:
        """
        Standard run method with custom prompt support
        
        Args:
            chunk: Text chunk to analyze
            context: Legal context from retrieval
            custom_prompt: Custom user instructions
            
        Returns:
            Finding with custom prompt integration
        """
        if not custom_prompt:
            return self.run(chunk, context)
        
        return self._perform_initial_analysis_with_custom_prompt(chunk, context, custom_prompt)

    def assess_confidence(self, finding: Finding, context: Dict[str, Any] = None) -> ConfidenceMetrics:
        """
        Bewertet die Confidence eines Findings basierend auf EU-Verfassungsrecht-Kriterien.
        
        Args:
            finding: Das zu bewertende Finding
            context: Kontext-Informationen (Retrieval, etc.)
            
        Returns:
            ConfidenceMetrics mit detaillierter Bewertung
        """
        if context is None:
            context = {}
        
        # 1) EU-Rechtsspezifische Bewertung (40%)
        eu_law_confidence = self._assess_eu_law_confidence(finding, context)
        
        # 2) Verfassungsrechtliche Konsistenz (30%)
        constitutional_consistency = self._assess_constitutional_consistency(finding)
        
        # 3) Quellenqualität (20%)
        source_quality = self._assess_source_quality(finding, context)
        
        # 4) Technische Qualität (10%)
        technical_quality = self._assess_technical_quality(finding)
        
        # Gewichtete Aggregation
        overall_confidence = (
            eu_law_confidence * 0.4 +
            constitutional_consistency * 0.3 +
            source_quality * 0.2 +
            technical_quality * 0.1
        )
        
        return ConfidenceMetrics(
            overall_confidence=float(max(0.0, min(1.0, overall_confidence))),
            factors={
                "eu_law_confidence": eu_law_confidence,
                "constitutional_consistency": constitutional_consistency,
                "source_quality": source_quality,
                "technical_quality": technical_quality
            },
            assessment_method="constitution_eu_verifier",
            timestamp=datetime.now().isoformat()
        )
    
    def _assess_eu_law_confidence(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Bewertet EU-rechtsspezifische Aspekte"""
        score = 0.5  # Basis-Score
        
        # EU-Zitationen prüfen
        citations = finding.citations or []
        eu_citations = [c for c in citations if any(x in c.upper() for x in ['CELEX:', 'ECLI:', 'ART.', 'VO (EU)', 'RL (EU)', 'AEUV', 'EUV'])]
        
        if eu_citations:
            score += 0.3
        if finding.hierarchy in ['eu_primacy', 'eu_supremacy']:
            score += 0.2
            
        return min(1.0, score)
    
    def _assess_constitutional_consistency(self, finding: Finding) -> float:
        """Bewertet verfassungsrechtliche Konsistenz"""
        score = 0.6  # Basis-Score
        
        # Grundgesetz-Referenzen prüfen
        citations = finding.citations or []
        gg_citations = [c for c in citations if any(x in c.upper() for x in ['GG', 'GRUNDGESETZ', 'ART. 20', 'ART. 23', 'ART. 79'])]
        
        if gg_citations:
            score += 0.2
        if finding.hierarchy in ['gg_supremacy', 'constitutional']:
            score += 0.2
            
        return min(1.0, score)
    
    def _assess_source_quality(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Bewertet Quellenqualität"""
        score = 0.5  # Basis-Score
        
        # Retrieval-Qualität aus Context
        retrieved_docs = context.get("retrieved_documents", [])
        if retrieved_docs:
            score += 0.2
            # Collection-Diversität bewerten
            collections = set(doc.get("source_collection", "") for doc in retrieved_docs)
            if len(collections) > 1:
                score += 0.1
            if any("eu_law" in col for col in collections):
                score += 0.1
            if any("bundesgesetze" in col for col in collections):
                score += 0.1
        
        # Web-Research-Ergebnisse
        web_results = finding.web_research_results or []
        if web_results:
            score += 0.1
            
        return min(1.0, score)
    
    def _assess_technical_quality(self, finding: Finding) -> float:
        """Bewertet technische Qualität"""
        score = 0.7  # Basis-Score
        
        # Citation-Qualität
        citations = finding.citations or []
        if citations:
            score += 0.1
            # Pinpoint-Qualität prüfen
            pinpoint_patterns = [
                r'ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+',
                r'\b(Rn\.|Randnummer|para\.?)\s*\d{1,4}\b',
                r'(^|\b)(Art\.|§)\s*\d+[a-zA-Z]*.*(Abs\.|Satz|S\.)\s*\d+'
            ]
            has_pinpoint = any(re.search(pattern, c) for c in citations for pattern in pinpoint_patterns)
            if has_pinpoint:
                score += 0.1
        
        # Details-Qualität
        if finding.details and isinstance(finding.details, dict):
            if finding.details.get("collision_analysis"):
                score += 0.1
            if finding.details.get("o3_detailed_reasoning"):
                score += 0.1
                
        return min(1.0, score)
