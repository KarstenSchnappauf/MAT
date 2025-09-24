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
from mas_legislative.tools.tavily_search import search_legal_topic, tavily_search
from mas_legislative.tools.deep_verify import nli_pairwise_conflicts
from mas_legislative.utils.logger import logger
from mas_legislative.utils.prompt_loader import load_prompt

class AdvancedStructureAgent(BaseAgent):
    """
    Advanced Structure Agent mit Kollisions-Awareness für:
    - Gliederung und Überschriften
    - Paragraphenfolge und Verweisungen  
    - Strukturelle Kollisionen zwischen Gesetzen
    - EU-Struktur vs. deutsche Gesetzesstruktur
    """
    
    def __init__(self):
        super().__init__()
        
        _pb = load_prompt("structure_agent", lang="de")
        self.system_prompt_standard = (
            "Du bist ein spezialisierter Strukturanalyst für deutsche und EU-Rechtsanalyse mit "
            "KOLLISIONS-AWARENESS. Prüfe SYSTEMATISCH:\n\n"
            
            "**DEUTSCHE GESETZESSTRUKTUR:**\n"
            "- Gliederung logisch und hierarchisch korrekt?\n"
            "- Überschriften präzise und vollständig?\n"
            "- Paragraphenfolge systematisch?\n"
            "- Verweisungen korrekt und vollständig?\n"
            "- Einleitungsformel und Schlussformel vorhanden?\n\n"
            
            "**EU-STRUKTUR vs. DEUTSCHE STRUKTUR:**\n"
            "- Strukturkollisionen bei EU-Richtlinien-Umsetzung?\n"
            "- Inkompatible Gliederungsansätze?\n"
            "- Verweisungskonflikte zwischen EU- und deutschem Recht?\n\n"
            
            "**STRUKTURELLE KOLLISIONS-DETEKTION:**\n"
            "- **Vertikale Konflikte:** EU-Strukturvorgaben vs. deutsche Systematik\n"
            "- **Horizontale Konflikte:** Inkonsistente Gliederung zwischen deutschen Gesetzen\n"
            "- **Systemübergreifende Konflikte:** Verschiedene Strukturparadigmen\n\n"
            
            "**STRUKTURELLE LÖSUNGSPRINZIPIEN:**\n"
            "- Lex superior: EU-Strukturvorgaben beachten\n"
            "- Lex specialis: Fachspezifische Gliederung vor allgemeiner\n"
            "- Systematische Kohärenz: Einheitliche Struktur innerhalb Rechtsgebiet\n\n"
            
            "**DETAILLIERTE STRUKTURREFERENZIERUNG:**\n"
            "- Exakte Gliederungsebenen (Teil/Kapitel/Abschnitt/Paragraph)\n"
            "- Vollständige Verweisungsketten\n"
            "- Relevante Strukturierungsrichtlinien\n\n"
            
            "Nutze verfügbare METADATEN (chunk_type, paragraph_level, references, law_title) "
            "für präzise Strukturanalyse.\n\n"
            "PINPOINT & METADATA HANDLING (verpflichtend):\n"
            "- Wenn 'metadata.pinpoint'/'metadata.anchor' vorhanden ist, verwende sie als Primärzitat ('citations') und spiegele in 'details.anchors'.\n"
            "- Nutze 'parent_law.law_abbreviation' als LAW‑HINTS, um Verweisungen/Zitationen zu vervollständigen.\n"
            "- Bei strukturellen Verweisen: setze Verweisungsfehler mit konkreten §/Art.‑Pinpoints.\n\n"
            "VERPFLICHTEND: Mindestens EIN Pinpoint-Zitat im Feld 'citations' (ECLI+Rn. bei Rechtsprechung ODER Art./§ mit Abs./Satz bei Normen).\n\n"
            
            "Antworte als JSON (inkl. remedy/hierarchy/citations bei Kollisionen):\n"
            "{{\n"
            "  'structure_issues': [{{'type': 'gliederung|überschrift|verweisung|hierarchie|kollision', 'description': '', 'severity': 'critical|high|medium|low', 'affected_element': '', 'suggested_fix': ''}}],\n"
            "  'collision_detected': bool,\n"
            "  'collision_type': 'vertical|horizontal|cross_system|structural|none',\n"
            "  'gliederung_korrekt': bool,\n"
            "  'überschriften_vollständig': bool,\n"
            "  'verweisungen_korrekt': bool,\n"
            "  'hierarchie_konsistent': bool,\n"
            "  'eu_struktur_kompatibel': bool,\n"
            "  'strukturelle_lücken': [{{'type': '', 'beschreibung': '', 'position': ''}}],\n"
            "  'verweisungsfehler': [{{'quelle': '', 'ziel': '', 'fehlertyp': '', 'korrektur': ''}}],\n"
            "  'norm_references': ['detaillierte referenzen'],\n"
            "  'citations': ['präzise zitate (Art./§, Abs., Rn./ECLI)'],\n"
            "  'resolution_strategy': 'strukturelle lösungsstrategie',\n"
            "  'remedy': 'amend|narrow-interpret|disapply',\n"
            "  'hierarchy': 'eu_primacy|lex_specialis|lex_posterior|gg_supremacy',\n"
            "  'confidence': 0.0-1.0,\n"
            "  'detailed_analysis': 'umfassende strukturanalyse',\n"
            "  'requires_web_research': bool\n"
            "}}"
        )
        if _pb and _pb.text:
            self.system_prompt_standard = _pb.text
        self.system_prompt_standard += (
            "\n\nCONSTRAINTS:\n"
            "- Gib ausschließlich valides JSON zurück.\n"
            "- Doppelter Evidenznachweis (Pinpoint + Kurz‑Zitatfenster mit Validierung) Pflicht; bei Mangel abstain + needs_additional_sources=true.\n"
            "- 'detailed_analysis' MUSS mindestens 2 vollständige Sätze enthalten (strukturelle Begründung mit Bezug auf die angeführten Pinpoints/Verweisungen).\n"
            "- Nutze wörtliche Originalnorm‑Zitate (Verweisungen/Gliederung) aus dem Kontext; lege Zitatfenster in 'details' ab.\n"
            "CHECKLISTE (nicht ausgeben): [Pinpoint] [Zitatfenster] [Verweisung konkret] [EU‑Kompatibilität geprüft]\n"
        )
        self.system_prompt_standard += (
            "\n\nDEEP‑RESEARCH VERHALTEN (verpflichtend):\n"
            "- Folge relevanten Links (autoritative Domains) begrenzt; Snapshots (sha256) speichern.\n"
            "- Prüfe Quell‑Konflikte (NLI); bei Widerspruch Nachrecherche starten.\n"
            "- Rechtsprechung via ECLI+Rn. im Volltext verifizieren.\n"
        )
        # Apply global directive to system prompt
        try:
            self.apply_global_prompt_rules()
        except Exception:
            pass
        
        self.model_name = get_agent_model("ADVANCED_STRUCTURE_AGENT") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("ADVANCED_STRUCTURE_AGENT") if 'get_agent_effort' in globals() else REASONING_EFFORT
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
            ("system", "{standard_prompt}"),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n\n"
                "RETRIEVED_CONTEXT:\n{context}\n\n"
                "SCRATCHPAD_KOLLISIONEN:\n{collision_context}\n\n"
                "METADATEN_KONTEXT:\n{metadata_context}\n\n"
                "CUSTOM_PROMPT:\n{custom_prompt}\n\n"
                "Führe eine systematische Strukturanalyse mit Kollisions-Awareness durch."
            ))
        ])
        
        self.preferred_collections = [QDRANT_COLLECTION, EU_LAW_COLLECTION]
        self.confidence_threshold = 0.7
    
    def create_structure_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced structure analysis with systematic validation."""
        return (
            # Phase 1: Structure Context Analysis
            RunnablePassthrough.assign(
                structure_indicators=lambda x: self._detect_structure_indicators(x),
                reference_chain_markers=lambda x: self._detect_reference_chains(x["chunk"]),
                eu_structure_markers=lambda x: self._detect_eu_structure_markers(x["context"]),
                definition_markers=lambda x: self._detect_definition_markers(x["chunk"]),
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
                metadata_context=lambda x: self._create_metadata_context(
                    x.get("chunk", ""), x.get("context", "")
                ),
            )
            # Phase 2: Conditional Structure Analysis
            | RunnableBranch(
                # Reference Chain Analysis Path
                (lambda x: x["reference_chain_markers"]["has_complex_references"],
                 self._create_reference_chain_analysis_chain()),
                # EU Structure Compatibility Path
                (lambda x: x["eu_structure_markers"]["has_eu_structure_conflicts"],
                 self._create_eu_structure_compatibility_chain()),
                # Definition Analysis Path
                (lambda x: x["definition_markers"]["has_definition_issues"],
                 self._create_definition_analysis_chain()),
                # Standard Structure Analysis
                self._create_standard_structure_chain()
            )
            # Phase 3: Parallel Structure Evidence Gathering
            | RunnableParallel({
                "structure_analysis": RunnablePassthrough(),
                "reference_validation": self._create_reference_validation_chain(),
                "definition_research": self._create_definition_research_chain(),
                "citation_enhancement": self._create_structure_citation_enhancement_chain(),
                "canonical_resolution": self._create_structure_canonical_chain()
            })
            # Phase 4: Structure Consensus Building
            | RunnableLambda(self._build_structure_consensus)
            # Phase 5: Structure Quality Enforcement
            | RunnableLambda(self._enforce_structure_quality)
            # Phase 6: Final Structure Assessment
            | RunnableLambda(self._finalize_structure_finding)
        )
    
    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the structure-specific LCEL chain."""
        return self.create_structure_analysis_lcel_chain()
        
    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        """Main structure analysis with scratchpad integration"""
        if scratchpad is None:
            scratchpad = AgentScratchpad()
            
        return self.run_with_scratchpad(chunk, context, scratchpad)
    
    def run_with_scratchpad(self, chunk: str, context: str, 
                          scratchpad: AgentScratchpad) -> Finding:
        """Enhanced structure checking with collision awareness"""
        start_time = time.time()
        
        logger.log_agent_start("STRUCTURE_AGENT", "structure_analysis", {
            "research_mode": scratchpad.research_mode,
            "collision_findings_available": len(scratchpad.collision_findings),
            "chunk_preview": chunk[:150]
        })
        
        # Create collision context from scratchpad
        collision_context = self._create_collision_context(scratchpad)
        
        # Create metadata context for structure analysis
        metadata_context = self._create_metadata_context(chunk, context)
        
        finding = self._run_standard_mode(
            chunk,
            context,
            scratchpad,
            collision_context,
            metadata_context,
        )
        try:
            claim = (finding.issue or "") + "\n" + str((finding.details or {}).get("structure_analysis", ""))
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
        """Create collision context from scratchpad for structure analysis"""
        if not scratchpad.collision_findings:
            return "Keine vorherigen Kollisionsbefunde verfügbar."
        
        context_parts = ["=== KOLLISIONS-KONTEXT FÜR STRUKTURANALYSE ==="]
        
        for collision in scratchpad.collision_findings:
            context_parts.append(
                f"- {collision.collision_type.upper()} Kollision ({collision.collision_severity}): "
                f"{collision.resolution_strategy[:100]}..."
            )
            
            # Highlight structural implications of existing collisions
            if collision.collision_type == "vertical" and "eu" in collision.resolution_strategy.lower():
                context_parts.append("  → EU-Strukturvorgaben in deutscher Gliederung beachten")
            elif collision.collision_type == "horizontal":
                context_parts.append("  → Strukturelle Konsistenz zwischen Gesetzen prüfen")
        
        return "\n".join(context_parts)
    
    def _create_metadata_context(self, chunk: str, context: str) -> str:
        """Create structure-specific metadata context"""
        # This would ideally extract metadata from retrieved documents
        # For now, we create a simple structural context
        
        structural_indicators = []
        
        # Look for structural elements in the chunk
        if "§" in chunk or "Art." in chunk:
            structural_indicators.append("Paragraphen/Artikel-Struktur erkannt")
        if any(word in chunk.lower() for word in ["kapitel", "abschnitt", "teil", "buch"]):
            structural_indicators.append("Gliederungsstruktur erkannt")
        if any(word in chunk.lower() for word in ["abs.", "satz", "nr.", "lit."]):
            structural_indicators.append("Hierarchische Unterstruktur erkannt")
        if "siehe" in chunk.lower() or "vgl." in chunk.lower():
            structural_indicators.append("Verweisungen erkannt")
        
        if structural_indicators:
            return "STRUKTURINDIKATOREN: " + ", ".join(structural_indicators)
        else:
            return "Keine spezifischen Strukturindikatoren erkannt."
    
    def _run_standard_mode(self, chunk: str, context: str, scratchpad: AgentScratchpad, 
                          collision_context: str, metadata_context: str) -> Finding:
        """Standard structure checking mode"""
        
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
            "metadata_context": metadata_context,
            "custom_prompt": scratchpad.custom_prompt
        })
        try:
            logger.log_agent_ai_message("STRUCTURE_AGENT", raw, kind="assistant", meta={"stage": "initial_analysis"})
        except Exception:
            pass
        
        return self._parse_structure_response(raw, "standard")
    
    def _parse_structure_response(self, raw_response: str, mode: str, chunk: Optional[str] = None, context: Optional[str] = None) -> Finding:
        """Parse structure analysis response"""
        
        try:
            data = json.loads(raw_response)
            
            # Determine severity based on structure issues
            issues = data.get("structure_issues", [])
            severity = "info"
            if issues:
                severities = [issue.get("severity", "low") for issue in issues]
                if "critical" in severities:
                    severity = "critical"
                elif "high" in severities:
                    severity = "high"
                elif "medium" in severities:
                    severity = "medium"
            
            # Also consider structural gaps and reference errors
            structural_gaps = data.get("strukturelle_lücken", [])
            reference_errors = data.get("verweisungsfehler", [])
            if (structural_gaps or reference_errors) and severity == "info":
                severity = "medium"
            
            finding = Finding(
                issue=data.get("detailed_analysis", "Strukturanalyse durchgeführt"),
                confidence=data.get("confidence", 0.5),
                norm_refs=[],  # Will be populated later
                severity=severity,
                details={
                    **data,
                    "analysis_mode": mode,
                    "structure_analysis_applied": True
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
                    chosen = []
                    for tok in cits:
                        tok_rows = [r for r in rows if r.get("token") == tok]
                        best = choose_best_canonical(tok_rows, anchor=tok, context=(context or "")) if tok_rows else None
                        if best:
                            chosen.append(best)
                    if chosen:
                        finding.canonical_sources = chosen
            except Exception:
                pass
            
            return finding
            
        except json.JSONDecodeError as e:
            f = Finding(
                issue=f"Strukturanalyse-Fehler: {raw_response[:200]}",
                confidence=0.3,
                severity="error",
                details={
                    "error": str(e),
                    "raw_response": raw_response[:500],
                    "analysis_mode": mode
                }
            )
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_top_level_citations(self, f)
            except Exception:
                pass
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                f = _BA.ensure_explanation(self, f, (chunk or ""), (context or ""), min_sentences=3)
            except Exception:
                pass
            return f
        except Exception as e:
            f = Finding(
                issue=f"Unerwarteter Fehler in Strukturanalyse: {str(e)}",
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

    def _run_reflection_cycle(self, chunk: str, context: str, collision_context: str = "", metadata_context: str = "") -> Optional[str]:
        """One-iteration LangGraph reflection loop for structure analysis."""
        try:
            builder = MessageGraph()

            def generate_node(state):
                reflection_text = ""
                for m in reversed(state):
                    if isinstance(m, AIMessage) and getattr(m, "name", "") == "reflection":
                        reflection_text = m.content
                        break
                user = (
                    f"DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n---\nSCRATCHPAD_KOLLISIONEN:\n{collision_context}\n---\nMETADATEN_KONTEXT:\n{metadata_context}\n\n"
                    "Pflicht: Pinpoints (Art./§ + Abs./Satz bzw. ECLI+Rn.), Verweisungen konkretisieren. Nur JSON."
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
                    "(3) autoritative/kanonische Quellen, (4) konkrete Verweisungsketten, (5) Struktur‑Kohärenz (EU‑Kompatibilität). "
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

    # --- LCEL helper chains and utilities (minimal, safe implementations) ---

    def _detect_structure_indicators(self, x: Dict[str, Any]) -> Dict[str, bool]:
        text = ((x.get("chunk", "") or "") + " " + (x.get("context", "") or "")).lower()
        return {
            "has_paragraphs": ("§" in text) or ("art." in text),
            "has_headings": any(t in text for t in ["kapitel", "abschnitt", "teil", "unterabschnitt", "buch"]),
        }

    def _detect_reference_chains(self, chunk: str) -> Dict[str, bool]:
        t = (chunk or "").lower()
        return {"has_complex_references": any(k in t for k in ["vgl.", "siehe", "verweist auf", "gem.", "i.s.d."])}

    def _detect_eu_structure_markers(self, context: str) -> Dict[str, bool]:
        t = (context or "").lower()
        return {"has_eu_structure_conflicts": ("richtlinie" in t or "verordnung" in t) and any(w in t for w in ["anhang", "kapitel", "artikel"]) }

    def _detect_definition_markers(self, chunk: str) -> Dict[str, bool]:
        t = (chunk or "").lower()
        return {"has_definition_issues": any(w in t for w in ["definition", "begriff", "ist im sinne", "bedeutet"]) }

    def _create_reference_chain_analysis_chain(self):
        ref_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: VERWEISUNGSKETTEN\nAnalysiere komplexe Verweisungsketten und konsistenz der Struktur."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere Verweisungen/Referenzketten. Nur JSON.")
        ])
        return (
            ref_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_structure_response(x.content, "reference_chain"))
        )

    def _create_eu_structure_compatibility_chain(self):
        eu_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: EU‑STRUKTURKOMPATIBILITÄT\nPrüfe Kompatibilität der deutschen Gliederung mit EU‑Vorgaben."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPrüfe EU‑Strukturkompatibilität. Nur JSON.")
        ])
        return (
            eu_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_structure_response(x.content, "eu_structure"))
        )

    def _create_definition_analysis_chain(self):
        def_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt_standard + "\n\nSPEZIALISIERUNG: DEFINITIONEN\nPrüfe Begriffs- und Definitionskonsistenz."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere Definitionen/Begriffe. Nur JSON.")
        ])
        return (
            def_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_structure_response(x.content, "definitions"))
        )

    def _create_standard_structure_chain(self):
        return (
            self.prompt_standard
            | self.llm
            | RunnableLambda(lambda x: self._parse_structure_response(x.content, "standard"))
        )

    def _create_reference_validation_chain(self):
        return RunnableLambda(lambda _: {"reference_validation": []})

    def _create_definition_research_chain(self):
        return RunnableLambda(lambda _: {"definition_research": []})

    def _create_structure_citation_enhancement_chain(self):
        return RunnableLambda(lambda _: {"citation_enhancement": []})

    def _create_structure_canonical_chain(self):
        return RunnableLambda(lambda _: {"canonical_sources": []})

    def _build_structure_consensus(self, parallel_results: Dict[str, Any]) -> Any:
        try:
            primary = parallel_results.get("structure_analysis")
            from mas_legislative.agents.base import Finding as _F
            if isinstance(primary, _F):
                return primary
            if isinstance(primary, str):
                return self._parse_structure_response(primary, "consensus")
            if isinstance(primary, dict) and primary:
                try:
                    return self._parse_structure_response(json.dumps(primary, ensure_ascii=False), "consensus")
                except Exception:
                    pass
        except Exception:
            pass
        return Finding(issue="Strukturanalyse (Consensus Fallback)", confidence=0.5, severity="info", details={})

    def _enforce_structure_quality(self, finding: Any) -> Any:
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            if isinstance(finding, Finding):
                finding = _BA.ensure_top_level_citations(self, finding)
        except Exception:
            pass
        return finding

    def _finalize_structure_finding(self, finding: Any) -> Finding:
        if isinstance(finding, Finding):
            return finding
        try:
            if isinstance(finding, dict):
                return self._parse_structure_response(json.dumps(finding, ensure_ascii=False), "finalize")
            if isinstance(finding, str):
                return self._parse_structure_response(finding, "finalize")
        except Exception:
            pass
        return Finding(issue="Strukturanalyse abgeschlossen (Final Fallback)", confidence=0.5, severity="info", details={})

# Backward compatibility
StructureAgent = AdvancedStructureAgent
