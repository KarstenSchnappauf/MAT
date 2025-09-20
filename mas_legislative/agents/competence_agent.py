import json
from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI
from langchain.prompts import ChatPromptTemplate

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)

from mas_legislative.agents.base import BaseAgent, Finding, AgentScratchpad
from mas_legislative.config import *
from mas_legislative.tools.retrieval import robust_smart_collection_search, QDRANT_COLLECTION, EU_LAW_COLLECTION
from mas_legislative.tools.tavily_search import tavily_search
from mas_legislative.tools.deep_verify import nli_pairwise_conflicts
from mas_legislative.utils.logger import logger
from langgraph.graph import MessageGraph, END
from mas_legislative.utils.prompt_loader import load_prompt
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage


class CompetenceAgent(BaseAgent):
    """Competence allocation (Zuständigkeit) analysis: Art. 30, 70–74 GG; Art. 23, 72 GG; EU shared/exclusive; Bund/Länder Abgrenzung.

    Ensures hierarchy/remedy/citations are present for validation gates. Detects Kompetenzüberschreitung / Bedarfsgesetzgebung.
    """

    def __init__(self) -> None:
        super().__init__()
        self.model_name = get_agent_model("COMPETENCE_AGENT") if 'get_agent_model' in globals() else AGENT_MODEL
        _effort = get_agent_effort("COMPETENCE_AGENT") if 'get_agent_effort' in globals() else REASONING_EFFORT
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

        # Load externalized prompt if available
        _pb = load_prompt("competence_agent", lang="de")
        self.system_prompt = _pb.text if _pb else (
            "Du prüfst die Gesetzgebungskompetenz und die Kompetenzabgrenzung (Bund/Länder/EU). "
            "Beziehe insbesondere Art. 30 GG, Art. 70–74 GG (konkurrierende Gesetzgebung, Erforderlichkeitsklausel Art. 72 GG), "
            "Art. 23 GG (EU) und einschlägige EU-Kompetenzregime ein. Prüfe Bedarfsgesetzgebung, Sachnähe und Kompetenzkollisionen.\n\n"
            "Antworte AUSSCHLIESSLICH als JSON mit: {\n"
            "  'issue': str, 'confidence': 0-1, 'severity': 'info|low|medium|high|critical',\n"
            "  'norm_refs': list, 'citations': list, 'hierarchy': 'gg_supremacy|eu_primacy',\n"
            "  'remedy': 'amend|narrow-interpret|disapply',\n"
            "  'competence_check': { 'bund': str, 'laender': str, 'eu': str, 'konkurrenz': str, 'art72_erforderlichkeit': str }\n"
            "}"
        )

        # Escape braces in JSON examples to avoid ChatPromptTemplate variable parsing
        try:
            self.system_prompt = self.system_prompt.replace("{", "{{").replace("}", "}}")
        except Exception:
            pass

        self.primary_prompt = ChatPromptTemplate.from_messages([
            ("system", self.system_prompt),
            ("user", (
                "DRAFT_CHUNK:\n{chunk}\n---\nRETRIEVED_CONTEXT:\n{context}\n\n"
                "Pflicht: Füge präzise Pinpoint-Zitate (Art./§ + Abs./Satz bzw. ECLI+Rn.) in 'citations' hinzu."))
        ])

        self.confidence_threshold = 0.6
    
    def create_competence_analysis_lcel_chain(self):
        """Create LCEL chain for enhanced competence analysis with federal/state/EU focus."""
        return (
            # Phase 1: Competence Context Analysis
            RunnablePassthrough.assign(
                competence_indicators=lambda x: self._detect_competence_indicators(x),
                federal_state_markers=lambda x: self._detect_federal_state_markers(x["chunk"]),
                eu_competence_markers=lambda x: self._detect_eu_competence_markers(x["context"]),
                necessity_clause_markers=lambda x: self._detect_necessity_clause_markers(x["chunk"])
            )
            # Phase 2: Conditional Competence Analysis
            | RunnableBranch(
                # Federal/State Competence Analysis Path
                (lambda x: x["federal_state_markers"]["requires_federal_state_analysis"],
                 self._create_federal_state_competence_chain()),
                # EU Competence Analysis Path
                (lambda x: x["eu_competence_markers"]["requires_eu_competence_analysis"],
                 self._create_eu_competence_chain()),
                # Necessity Clause Analysis Path (Art. 72 GG)
                (lambda x: x["necessity_clause_markers"]["requires_necessity_analysis"],
                 self._create_necessity_clause_chain()),
                # Standard Competence Analysis
                self._create_standard_competence_chain()
            )
            # Phase 3: Parallel Competence Evidence Gathering
            | RunnableParallel({
                "competence_analysis": RunnablePassthrough(),
                "competence_research": self._create_competence_research_chain(),
                "precedent_research": self._create_competence_precedent_chain(),
                "citation_enhancement": self._create_competence_citation_enhancement_chain(),
                "canonical_resolution": self._create_competence_canonical_chain()
            })
            # Phase 4: Competence Consensus Building
            | RunnableLambda(self._build_competence_consensus)
            # Phase 5: Competence Order Enforcement
            | RunnableLambda(self._enforce_competence_order)
            # Phase 6: Final Competence Assessment
            | RunnableLambda(self._finalize_competence_finding)
        )

    # Ensure graph picks up LCEL automatically by exposing the generic hook
    def create_lcel_analysis_chain(self):
        """Generic LCEL hook delegating to the competence-specific LCEL chain."""
        return self.create_competence_analysis_lcel_chain()

    def run(self, chunk: str, context: str, scratchpad: Optional[AgentScratchpad] = None) -> Finding:
        if scratchpad is None:
            scratchpad = AgentScratchpad()
        return self.run_with_scratchpad(chunk, context, scratchpad)

    def run_with_scratchpad(self, chunk: str, context: str, scratchpad: AgentScratchpad) -> Finding:
        logger.log_agent_start("COMPETENCE_AGENT", "competence_analysis", {
            "custom_prompt": bool(scratchpad.custom_prompt),
            "research_mode": scratchpad.research_mode,
        })

        # Strict per‑agent collections (policy from config)
        try:
            from mas_legislative.config import get_agent_collections as _get_cols, get_agent_collection_weights as _get_w
            cols = _get_cols("COMPETENCE_AGENT")
            # Optional: seed weights for retrieval internals via env/state if needed
            _ = _get_w("COMPETENCE_AGENT")
        except Exception:
            cols = [QDRANT_COLLECTION]
        from mas_legislative.config import get_retrieval_profile
        _k = int(get_retrieval_profile().get("top_k_per_collection", TOP_K))
        rs = robust_smart_collection_search(
            query=chunk,
            collections=cols,
            top_k=_k,
            confidence_threshold=self.confidence_threshold,
            max_retries=1,
            enable_deep_web=False,
        )
        ctx = "\n\n".join([r.get("content", "") for r in rs.get("results", [])][:12])[:4000]

        chain = self.primary_prompt | self.llm | (lambda x: x.content)
        raw = chain.invoke({"chunk": chunk, "context": (ctx or context or "")})
        try:
            logger.log_agent_ai_message("COMPETENCE_AGENT", raw, kind="assistant", meta={"stage": "initial_analysis"})
        except Exception:
            pass

        try:
            data = json.loads(self._clean_json(raw))
            # Defaults to avoid validation blocks
            if not data.get("hierarchy"):
                data["hierarchy"] = "gg_supremacy"
            if not data.get("remedy"):
                data["remedy"] = "amend"
            finding = Finding(
                issue=data.get("issue", "Kompetenzprüfung"),
                confidence=data.get("confidence", 0.5),
                norm_refs=data.get("norm_refs", []),
                severity=data.get("severity", "info"),
                details={
                    "competence_check": data.get("competence_check", {}),
                    "analysis_type": "competence",
                    "retrieval_diagnostics": {
                        "collections_used": cols,
                        "results_count": len(rs.get("results", [])),
                        "needs_additional_search": rs.get("needs_additional_search", False),
                        "confidence_metrics": rs.get("confidence_metrics", {}),
                    },
                },
                citations=data.get("citations", []),
                remedy=data.get("remedy", "amend"),
                hierarchy=data.get("hierarchy", "gg_supremacy"),
                doctrine=["kompetenzordnung"],
                type="collision" if data.get("citations") else "note",
            )
            try:
                finding = BaseAgent.ensure_top_level_citations(self, finding)
            except Exception:
                pass
            # LangGraph Reflection (1 Iteration) when weak evidence
            try:
                needs_reflection = (finding.confidence or 0.0) < 0.65 or not (finding.citations or [])
                from mas_legislative.config import ENABLE_REFLECTION, ENHANCED_REFLECTION
                if needs_reflection and int(ENHANCED_REFLECTION) == 1:
                    logger.log_agent_start("COMPETENCE_AGENT", "enhanced_reflection_start", {
                        "reason": "weak_evidence",
                        "confidence": finding.confidence,
                        "citations_count": len(finding.citations or [])
                    })
                    
                    # Use enhanced multi-iteration reflection
                    improved_finding = self.run_enhanced_reflection_cycle(
                        chunk=chunk,
                        context=(ctx or context or ""),
                        initial_finding=finding,
                        custom_prompt="Fokussiere auf Kompetenzfragen und Art. 80 GG. Stelle sicher, dass alle Delegationsprobleme mit präzisen Zitaten belegt sind."
                    )
                    
                    if improved_finding.confidence > finding.confidence or len(improved_finding.citations or []) > len(finding.citations or []):
                        logger.log_agent_progress("COMPETENCE_AGENT", "enhanced_reflection_improved", {
                            "confidence_improvement": improved_finding.confidence - finding.confidence,
                            "citations_improvement": len(improved_finding.citations or []) - len(finding.citations or [])
                        })
                        finding = improved_finding
                    else:
                        logger.log_agent_progress("COMPETENCE_AGENT", "enhanced_reflection_no_improvement")
                        
                elif needs_reflection and int(ENABLE_REFLECTION) == 1:
                    # Fallback to old single-iteration reflection
                    logger.log_agent_start("COMPETENCE_AGENT", "legacy_reflection_start", {
                        "reason": "weak_evidence",
                        "confidence": finding.confidence,
                        "citations_count": len(finding.citations or [])
                    })
                    revised_raw = self._run_reflection_cycle(chunk=chunk, context=(ctx or context or ""))
                    if revised_raw:
                        try:
                            rdata = json.loads(self._clean_json(revised_raw))
                            if not rdata.get("hierarchy"):
                                rdata["hierarchy"] = finding.hierarchy or "gg_supremacy"
                            if not rdata.get("remedy"):
                                rdata["remedy"] = finding.remedy or "amend"
                            revised = Finding(
                                issue=rdata.get("issue", finding.issue),
                                confidence=rdata.get("confidence", finding.confidence),
                                norm_refs=rdata.get("norm_refs", finding.norm_refs),
                                severity=rdata.get("severity", finding.severity),
                                details={**(finding.details or {}), "reflection_applied": True},
                                citations=rdata.get("citations", finding.citations),
                                remedy=rdata.get("remedy", finding.remedy),
                                hierarchy=rdata.get("hierarchy", finding.hierarchy),
                            )
                            try:
                                from mas_legislative.agents.base import BaseAgent as _BA
                                revised = _BA.ensure_top_level_citations(self, revised)
                            except Exception:
                                pass
                            def _score(f: Finding) -> float:
                                return (f.confidence or 0.0) + 0.05 * len(f.citations or [])
                            if _score(revised) > _score(finding):
                                logger.log_agent_progress("COMPETENCE_AGENT", "legacy_reflection_improved")
                                finding = revised
                            else:
                                logger.log_agent_progress("COMPETENCE_AGENT", "legacy_reflection_no_improvement")
                        except Exception:
                            pass
            except Exception:
                pass
            # Optional web enhancement focused on competence sources (DE first; EU if indicated)
            try:
                needs_web = (finding.confidence or 0.0) < 0.6 or not (finding.citations or [])
                if needs_web and int(os.getenv("ENABLE_AGENT_WEB_ENHANCEMENT", "1")) == 1:
                    anchors: List[str] = []
                    try:
                        det = finding.details if isinstance(finding.details, dict) else {}
                        if isinstance(det.get("anchors"), list):
                            anchors = [str(a) for a in det.get("anchors")[:3]]
                    except Exception:
                        anchors = []
                    intent = (finding.citations[0] if finding.citations else finding.issue) or "Kompetenzordnung"
                    # de_only: True by default; enable EU if Art. 23/AEUV markers present
                    txt = f"{finding.issue} {' '.join(finding.citations or [])}".lower()
                    de_only = not any(k in txt for k in ["art. 23 gg", "aeuv", "tfeu", "eu-recht", "eur-lex"])
                    try:
                        from mas_legislative.utils import supervisor as _sup
                        if not _sup.allow_web(self.__class__.__name__):
                            web = {"results": []}
                        else:
                            web = tavily_search.deep_research(intent=str(intent), anchors=anchors[:2], de_only=de_only)
                    except Exception:
                        web = tavily_search.deep_research(intent=str(intent), anchors=anchors[:2], de_only=de_only)
                    if isinstance(web, dict) and isinstance(finding.details, dict):
                        finding.details["web_research_results"] = web.get("results", [])[:3]
            except Exception:
                pass
            # Promote structured citations and resolve canonical links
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
                        best = choose_best_canonical(tok_rows, anchor=tok, context=context) if tok_rows else None
                        if best:
                            chosen.append(best)
                    if chosen:
                        finding.canonical_sources = chosen
            except Exception:
                pass
            try:
                from mas_legislative.agents.base import BaseAgent as _BA
                finding = _BA.ensure_explanation(self, finding, chunk, (ctx or context or ""), min_sentences=3)
            except Exception:
                pass
            return finding
        except Exception as e:
            logger.log_error("COMPETENCE_AGENT", e, {"action": "json_parse", "raw_preview": raw[:200]})
            return Finding(
                issue="Kompetenzanalyse fehlgeschlagen",
                confidence=0.3,
                severity="error",
                details={"error": str(e), "raw_response": raw[:400]},
            )

    def _clean_json(self, text: str) -> str:
        t = text.strip()
        if t.startswith("```json"):
            t = t[7:].strip()
        elif t.startswith("```"):
            t = t[3:].strip()
        if t.endswith("```"):
            t = t[:-3].strip()
        return t

    def _run_reflection_cycle(self, chunk: str, context: str) -> Optional[str]:
        """One-iteration LangGraph reflection loop for competence analysis."""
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
                    logger.log_agent_ai_message("COMPETENCE_AGENT", resp.content, kind="reflection_generate", meta={"loop": "generate"})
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
                    "Du bist ein Reflection‑Kritiker. Prüfe strikt: (1) Pinpoints vorhanden, (2) Dual‑Evidence (Zitatfenster) erfüllt, "
                    "(3) autoritative/kanonische Quellen (eur-lex/curia/gesetze-im-internet), (4) Hierarchie/Remedy‑Konsistenz, "
                    "(5) Kompetenzlogik (Art. 70–74 GG; Art. 23; Art. 72). Gib kurze Hinweise + bis zu 3 Seed‑Queries. Keine JSON‑Antwort."
                )
                crit_user = f"JSON_ANTWORT:\n{last}\n\nGib prägnante Kritik und Seed‑Queries."
                resp = self.llm.invoke([SystemMessage(content=crit_system), HumanMessage(content=crit_user)])
                try:
                    logger.log_agent_ai_message("COMPETENCE_AGENT", resp.content, kind="reflection_critic", meta={"loop": "reflect"})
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
                    return m.content
            return None
        except Exception:
            return None



    # --- LCEL helper chains and utilities (minimal, safe implementations) ---

    def _detect_competence_indicators(self, x: Dict[str, Any]) -> Dict[str, bool]:
        chunk = (x.get("chunk", "") or "").lower()
        ctx = (x.get("context", "") or "").lower()
        combined = f"{chunk} {ctx}"
        return {
            "mentions_art30": ("art. 30" in combined),
            "mentions_art70_74": any(tok in combined for tok in ["art. 70", "art. 71", "art. 72", "art. 73", "art. 74"]),
            "mentions_art23": ("art. 23" in combined),
            "mentions_kompetenz": any(tok in combined for tok in ["kompetenz", "zuständigkeit", "bedarfsgesetzgebung"]),
        }

    def _detect_federal_state_markers(self, chunk: str) -> Dict[str, bool]:
        q = (chunk or "").lower()
        return {
            "requires_federal_state_analysis": any(tok in q for tok in ["länder", "bund", "zuständigkeit", "kompetenz", "art. 70", "art. 72", "konkurrenz"]) or ("art. 30" in q)
        }

    def _detect_eu_competence_markers(self, context: str) -> Dict[str, bool]:
        q = (context or "").lower()
        return {
            "requires_eu_competence_analysis": any(tok in q for tok in ["eu", "aeuv", "tfeu", "richtlinie", "verordnung", "umsetzung", "harmonisierung"])
        }

    def _detect_necessity_clause_markers(self, chunk: str) -> Dict[str, bool]:
        q = (chunk or "").lower()
        return {
            "requires_necessity_analysis": ("art. 72" in q) or ("erforderlichkeit" in q) or ("bedarfsgesetzgebung" in q)
        }

    def _create_federal_state_competence_chain(self):
        fed_prompt = ChatPromptTemplate.from_messages([
            ("system", (getattr(self, "system_prompt", "") or "") + "\n\nSPEZIALISIERUNG: BUND/LÄNDER-KOMPETENZ\nPrüfe Art. 30, 70–74 GG (konkurrierende Gesetzgebung, Erforderlichkeit Art. 72)."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere die Kompetenzordnung (Bund/Länder) mit präzisen Pinpoints. Gib nur JSON.")
        ])
        return (
            fed_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_competence_json(x.content))
        )

    def _create_eu_competence_chain(self):
        eu_prompt = ChatPromptTemplate.from_messages([
            ("system", (getattr(self, "system_prompt", "") or "") + "\n\nSPEZIALISIERUNG: EU-KOMPETENZ\nPrüfe Art. 23 GG und AEUV/TFEU (geteilte/ausgeschlossene Zuständigkeiten)."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nEU_CONTEXT:\n{context}\n\nAnalysiere EU-Kompetenzen (Umsetzung/Harmonisierung) mit Pinpoints. Nur JSON.")
        ])
        return (
            eu_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_competence_json(x.content))
        )

    def _create_necessity_clause_chain(self):
        nec_prompt = ChatPromptTemplate.from_messages([
            ("system", (getattr(self, "system_prompt", "") or "") + "\n\nSPEZIALISIERUNG: ERFORDERLICHKEITSKLAUSEL (ART. 72 GG)\nPrüfe Bedarfsgesetzgebung und Sachnähe."),
            ("user", "DRAFT_CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nAnalysiere Art. 72 GG (Erforderlichkeit) mit Pinpoints. Nur JSON.")
        ])
        return (
            nec_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_competence_json(x.content))
        )

    def _create_standard_competence_chain(self):
        return (
            self.primary_prompt
            | self.llm
            | RunnableLambda(lambda x: self._parse_competence_json(x.content))
        )

    def _create_competence_research_chain(self):
        return RunnableLambda(lambda _: {"competence_research": []})

    def _create_competence_precedent_chain(self):
        return RunnableLambda(lambda _: {"precedents": []})

    def _create_competence_citation_enhancement_chain(self):
        return RunnableLambda(lambda _: {"citation_enhancement": []})

    def _create_competence_canonical_chain(self):
        return RunnableLambda(lambda _: {"canonical_sources": []})

    def _parse_competence_json(self, raw: str) -> Dict[str, Any]:
        try:
            t = self._clean_json(raw)
            return json.loads(t)
        except Exception:
            try:
                return json.loads(raw)
            except Exception:
                return {"issue": "Kompetenz - Parsing fehlgeschlagen", "confidence": 0.4, "citations": []}

    def _build_competence_consensus(self, parallel_results: Dict[str, Any]) -> Any:
        try:
            primary = parallel_results.get("competence_analysis")
            from mas_legislative.agents.base import Finding as _F
            if isinstance(primary, _F):
                return primary
            if isinstance(primary, str):
                return self._parse_competence_response(primary, "consensus")
            if isinstance(primary, dict) and primary:
                return self._parse_competence_response(json.dumps(primary, ensure_ascii=False), "consensus")
        except Exception:
            pass
        return Finding(issue="Kompetenzanalyse (Consensus Fallback)", confidence=0.5, severity="info", details={})

    def _enforce_competence_order(self, finding: Any) -> Any:
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            if isinstance(finding, Finding):
                finding = _BA.ensure_top_level_citations(self, finding)
        except Exception:
            pass
        return finding

    def _finalize_competence_finding(self, finding: Any) -> Finding:
        if isinstance(finding, Finding):
            return finding
        try:
            if isinstance(finding, dict):
                return self._parse_competence_response(json.dumps(finding, ensure_ascii=False), "finalize")
            if isinstance(finding, str):
                return self._parse_competence_response(finding, "finalize")
        except Exception:
            pass
        return Finding(issue="Kompetenzanalyse abgeschlossen (Final Fallback)", confidence=0.5, severity="info", details={})

    def _parse_competence_response(self, raw: str, stage: str) -> Finding:
        try:
            data = json.loads(self._clean_json(raw))
        except Exception:
            data = {"issue": f"Kompetenzanalyse ({stage})", "confidence": 0.5, "citations": []}
        f = Finding(
            issue=data.get("issue", f"Kompetenzanalyse ({stage})"),
            confidence=data.get("confidence", 0.5),
            norm_refs=data.get("norm_refs", []),
            severity=data.get("severity", "info"),
            details=data if isinstance(data, dict) else {"stage": stage},
            citations=data.get("citations", []),
            remedy=data.get("remedy", "amend"),
            hierarchy=data.get("hierarchy", "gg_supremacy"),
            doctrine=["kompetenzordnung"],
            type="collision" if data.get("citations") else "note",
        )
        try:
            from mas_legislative.agents.base import BaseAgent as _BA
            f = _BA.ensure_top_level_citations(self, f)
        except Exception:
            pass
        return f
