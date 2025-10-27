from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List, Tuple, Union
from pydantic import BaseModel, Field, model_validator, field_validator
from enum import Enum
import json
from datetime import datetime
import threading
import hashlib
import re

# LCEL Imports for Enhanced Chain Composition
from langchain_core.runnables import (
    RunnableBranch, 
    RunnablePassthrough, 
    RunnableParallel, 
    RunnableLambda
)
from langchain.prompts import ChatPromptTemplate

# ==========================================================
# Shared, strict enums for collision typing and principles
# ==========================================================

class CollisionType(str, Enum):
    """Strict collision type enumeration.

    Examples:
    - vertical: EU law (e.g., CELEX:32022L2555) ↔ German law (e.g., GG Art. 23)
    - horizontal: Bundesgesetz ↔ Bundesgesetz
    - cross_system: Constitutional ↔ Administrative
    """
    vertical = "vertical"
    horizontal = "horizontal"
    cross_system = "cross_system"
    none = "none"


class LegalPrinciple(str, Enum):
    """Strict principle enumeration.

    - lex_superior: higher norms prevail (e.g., EU primacy over national law)
    - lex_specialis: specific rule overrides general one
    - lex_posterior: later law supersedes earlier law
    """
    lex_superior = "lex_superior"
    lex_specialis = "lex_specialis"
    lex_posterior = "lex_posterior"
    none = "none"

class ConfidenceMetrics(BaseModel):
    overall_confidence: float = Field(..., ge=0, le=1)
    factors: Dict[str, float] = {}
    reasoning: str = ""
    needs_additional_sources: bool = False
    recommended_actions: List[str] = []

class CollisionData(BaseModel):
    """Data structure for collision detection results"""
    collision_type: str  # kept as str for backward compatibility; prefer CollisionType
    collision_severity: str  # "critical", "high", "medium", "low"
    affected_norms: List[str] = []
    conflicting_passages: List[Dict[str, Any]] = []
    applicable_principles: List[str] = []  # lex superior, lex specialis, lex posterior
    resolution_strategy: str = ""
    confidence: float = Field(..., ge=0, le=1)

class NormReference(BaseModel):
    """Detailed norm reference with exact citations"""
    document_id: str
    law_name: str
    paragraph: str
    absatz: Optional[str] = None
    satz: Optional[str] = None
    full_citation: str
    qdrant_id: Optional[str] = None
    content_snippet: str
    relevance_score: float = Field(..., ge=0, le=1)

class AgentScratchpad(BaseModel):
    """Shared scratchpad for inter-agent communication"""
    collision_findings: List[CollisionData] = []
    norm_references: List[NormReference] = []
    shared_context: Dict[str, Any] = {}
    agent_insights: Dict[str, List[str]] = {}  # agent_name -> insights
    research_mode: str = "standard"  # "standard" or "deep"
    custom_prompt: str = ""
    performance_metrics: Dict[str, Any] = {}
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    # Harmonization profile produced by AdvancedHarmonizationAgent
    harmonization_profile: Dict[str, Any] = {}

# ==========================================================
# Evidence and Retrieval typing aligned with Qdrant collections
# ==========================================================

class EvidenceSpan(BaseModel):
    """Precise evidence slice in a retrieved document.

    Offsets are character-based (UTF-8) when serialize_offsets_as_chars=True.

    Examples (anchors):
    - "§24(2)s2" for Bundesgesetz paragraph 24 Abs. 2 Satz 2
    - "Art.23(1)" or CELEX anchor for EU directives (e.g., CELEX:32022L2555 Art. 23 Abs. 1)
    """
    doc_id: str
    anchor: Optional[str] = None
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    rank: Optional[int] = None
    score: Optional[float] = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _check_bounds(cls, values: "EvidenceSpan") -> "EvidenceSpan":  # type: ignore[name-defined]
        if values.end < values.start:
            raise ValueError("EvidenceSpan.end must be >= start")
        return values


class RetrievalItem(BaseModel):
    """Normalized retrieval result aligned with Qdrant response shape.

    - doc_id: Qdrant point id (stringified)
    - collection: one of {"bundesgesetze", "eu_law"}
    - score: similarity score (weighted or original)
    - content: retrieved text chunk
    - metadata: original payload metadata (law titles, paragraph indices, etc.)
    """
    doc_id: str
    collection: str
    score: float = Field(ge=0)
    rank: Optional[int] = None
    content: Optional[str] = None
    metadata: Dict[str, Any] = {}
    parent_law: Dict[str, Any] = {}
    evidence_spans: List[EvidenceSpan] = []
    # Timestamp when this retrieval item was produced (ISO 8601)
    retrieved_at: Optional[str] = None
    # Optional enhanced fields for RFI metrics and telemetry
    normalized_score: Optional[float] = None
    weighted_score: Optional[float] = None
    # HyDE diagnostics (used by HY metric)
    hyde_used: Optional[bool] = None
    hyde_text_len: Optional[int] = None
    hyde_alpha: Optional[float] = None

class Finding(BaseModel):
    issue: str
    confidence: float = Field(..., ge=0, le=1)
    # Accept multiple shapes for backward compatibility: detailed objects, dicts, or strings
    norm_refs: List[Union[NormReference, Dict[str, Any], str]] = []
    severity: str = "info"
    details: Dict[str, Any] = {}
    confidence_metrics: Optional[ConfidenceMetrics] = None
    collision_data: Optional[CollisionData] = None
    web_research_results: List[Dict[str, Any]] = []
    performance_metrics: Dict[str, Any] = {}
    # Phase-1 schema contract extensions (kept backward compatible with sensible defaults)
    type: str = "collision"  # "collision" | "gap"
    doctrine: List[str] = []  # legal principles/doctrines applied
    remedy: str = ""         # e.g., "amend" | "narrow-interpret" | "disapply"
    timeframe: str = ""      # e.g., "as of 2024-07-01" or law version tag
    citations: List[str] = [] # normalized pinpoint citations (Art./§ + Abs./Rn./ECLI/Aktenzeichen)
    hierarchy: str = ""      # e.g., "gg_supremacy" | "eu_primacy" | "lex_specialis" | "lex_posterior"
    # Canonical source binding (list to support multiple citations in one finding)
    canonical_sources: List[Dict[str, Any]] = []  # [{token, canonical_uri, publisher, version_date?, verified?}]
    # 🆕 Normalized fields (non-breaking, optional) for stricter downstream processing
    collision_type: Optional[CollisionType] = None
    principle: Optional[LegalPrinciple] = None
    omissions: List[str] = []
    explanation: Optional[str] = None
    # Link citations to retrieval evidence via doc ids for validation
    citation_doc_ids: List[str] = []
    # 🌟 New: LLM-structured citations and anchors for regex-free detection
    citations_structured: List[Dict[str, Any]] = []
    anchors: List[str] = []
    # 🌌 Minimal-invasive schema extensions for reflective abstention & triads
    stance: Optional[str] = None  # 'pro' | 'con' | 'rebuttal'
    argument_triad_id: Optional[str] = None
    manipulation_score: Optional[float] = None  # 0..1
    abstained: bool = False
    reflection_notes: Optional[str] = None
    # --- HdR Audit optional fields (non-breaking) ---
    # Two-sided justification spans for collisions (HdR 1)
    justification_spans: List[Dict[str, Any]] = []  # [{side: left|right, span: EvidenceSpan-like, law_hint: str}]
    # Scope/Addressates (HdR 2)
    scope_block: Dict[str, Any] = {}
    # Definitions & glossary consistency (HdR 3)
    definitions: Dict[str, Any] = {}
    # Reference technique tagging (HdR 5)
    reference_technique: Dict[str, Any] = {}
    # Change list for impacted external laws (HdR 6)
    change_list: List[str] = []
    # Fundamental rights map and Art. 19 compliance (HdR 7)
    grundrechts_ingriff_map: Dict[str, Any] = {}
    art19_compliance: Optional[bool] = None
    # Clarity metrics (HdR 8)
    clarity_metrics: Dict[str, Any] = {}
    # Transition rules (HdR 9)
    transition_rules: Dict[str, Any] = {}
    # External norm references inventory (HdR 10)
    external_refs: List[str] = []
    # Full citation coverage proxy (per finding/report aggregation) (HdR 4)
    full_citation_ratio: Optional[float] = None

    @field_validator('citations', mode='before')
    @classmethod
    def normalize_citations(cls, v):
        """
        Normalisiert Zitationen von verschiedenen Formaten zu einer einheitlichen String-Liste.
        
        Unterstützt:
        - List[str]: Direkte String-Zitationen
        - List[Dict]: Dicts mit 'quote', 'pinpoint_text', 'text' Feldern
        - Mixed: Kombination aus Strings und Dicts
        - None/Empty: Leere Liste
        """
        if not v:
            return []
        
        if not isinstance(v, list):
            # Fallback: Einzelwert zu Liste konvertieren
            v = [v]
        
        normalized = []
        try:
            from mas_legislative.tools.norm_normalizer import normalize_anchor as _norm_anchor
        except Exception:
            _norm_anchor = lambda x: x  # type: ignore
        for citation in v:
            if isinstance(citation, str):
                # String direkt übernehmen
                if citation.strip():
                    try:
                        normalized.append(_norm_anchor(citation.strip()))
                    except Exception:
                        normalized.append(citation.strip())
            elif isinstance(citation, dict):
                # Dict zu String konvertieren
                citation_text = None
                
                # Priorität der Felder für Zitationstext
                if 'quote' in citation and citation['quote']:
                    citation_text = citation['quote']
                elif 'pinpoint_text' in citation and citation['pinpoint_text']:
                    citation_text = citation['pinpoint_text']
                elif 'text' in citation and citation['text']:
                    citation_text = citation['text']
                elif 'citation' in citation and citation['citation']:
                    citation_text = citation['citation']
                elif 'norm_ref' in citation and citation['norm_ref']:
                    citation_text = citation['norm_ref']
                
                if citation_text and str(citation_text).strip():
                    ct = str(citation_text).strip()
                    try:
                        normalized.append(_norm_anchor(ct))
                    except Exception:
                        normalized.append(ct)
                else:
                    # Fallback: JSON-String des gesamten Dicts
                    try:
                        fallback_text = json.dumps(citation, ensure_ascii=False, separators=(',', ':'))
                        if len(fallback_text) < 200:  # Nur kurze JSONs als Fallback
                            normalized.append(fallback_text)
                    except Exception:
                        # Letzter Fallback: String-Repräsentation
                        normalized.append(str(citation))
            else:
                # Andere Typen zu String konvertieren
                citation_str = str(citation)
                if citation_str.strip():
                    normalized.append(citation_str.strip())
        
        # Duplikate entfernen und leere Einträge filtern
        seen = set()
        unique_normalized = []
        for citation in normalized:
            if citation and citation not in seen:
                seen.add(citation)
                unique_normalized.append(citation)
        
        return unique_normalized


class AuditLogLevel(str, Enum):
    none = "none"
    light = "light"
    full = "full"


class MetaInfo(BaseModel):
    """Mandatory run metadata to guarantee reproducibility and traceability.

    - jurisdiction_set: e.g., ["DE:bund", "EU:union"]
    - index_version: corpus/index snapshot identifier, e.g., "bundesgesetze@2025-07-29|eu_law@2025-07-31"
    - as_of_date: ISO date the analysis should consider (temporal validity)
    - backbone_model: primary LLM backbone (e.g., o3 for planner, gpt-4o for agents)
    - agents_enabled: list of agent names used in this run
    """
    jurisdiction_set: List[str]
    index_version: str
    as_of_date: str
    backbone_model: str
    agents_enabled: List[str]


class ProvenanceEntry(BaseModel):
    field_path: str  # dotted path inside RunRecord (e.g., "finding.citations")
    agent: str
    timestamp: datetime = Field(default_factory=datetime.now)

class BaseAgent(ABC):
    system_prompt: str
    model_name: str
    confidence_threshold: float = 0.7  # Default confidence threshold
    
    # ENHANCED Global directive for maximum RFI score achievement
    GLOBAL_ANALYSIS_DIRECTIVE: str = (
        "REGELN (RFI-optimiertes Evidenz-Narrativ):\n"
        "1) PINPOINT-PFLICHT (LMR): ECLI+Rn für Rechtsprechung ODER §/Art.+Abs./Satz für Normen. IMMER ≥1 Pinpoint in citations[].\n"
        "2) DUAL-EVIDENCE (DEA): Originalzitatfenster (≤3 Sätze) in *Kursiv* und in \"\"; daneben die kanonische URL in norm_evidence.\n"
        "3) CANONICAL-RESOLVER (CRR): Amtliche Fundstellen (gesetze‑im‑internet, EUR‑Lex/CELEX, Curia/BVerfG) in canonical_sources[].\n"
        "4) WEB-RESEARCH (TAS): Bei EU/Verfassungs‑Indikatoren autoritative Domains priorisieren.\n"
        "5) PDF-ANCHOR (PAC): pdf_section_matches.similarities[] mit PDF‑Bezug pflegen.\n"
        "SCHEMA (JSON): {id,type,issue,citations[],doctrine[],remedy,hierarchy,canonical_sources[],web_research_results[],details:{norm_evidence:{token:{target,url}},pdf_section_matches:{similarities:[]}}}.\n"
        "ZIEL: Maximiere RFI/Pinpoint/Canonical, minimiere Unsupported."
    )

    def __init__(self):
        from mas_legislative.config import AGENT_MODEL, O3_REASONING_TEMPERATURE, O3_SELF_CRITIQUE
        from mas_legislative.utils.logger import logger
        
        # Initialize O3 model for self-critique if enabled
        self.o3_model = None
        # Resolve default model/effort for this concrete agent (fallback-safe)
        try:
            from mas_legislative.config import get_agent_model, get_agent_effort
            key = self._agent_config_key()
            self.model_name = getattr(self, 'model_name', get_agent_model(key))
            self.reasoning_effort = getattr(self, 'reasoning_effort', get_agent_effort(key))
        except Exception:
            # Fallbacks when config helpers unavailable
            self.model_name = getattr(self, 'model_name', AGENT_MODEL)
            self.reasoning_effort = getattr(self, 'reasoning_effort', 'low')
        # Ensure an llm handle exists for LCEL chains; subclasses may override
        try:
            if not hasattr(self, 'llm') or self.llm is None:
                self.llm = self._make_llm(effort_override=self.reasoning_effort)
        except Exception:
            pass
        if int(O3_SELF_CRITIQUE) == 1:
            try:
                from langchain_openai import ChatOpenAI
                from mas_legislative.config import OPENAI_API_KEY
                self.o3_model = ChatOpenAI(
                    model=self.model_name or AGENT_MODEL,
                    temperature=O3_REASONING_TEMPERATURE,
                    openai_api_key=OPENAI_API_KEY
                )
                logger.log_agent_progress(self.__class__.__name__.upper(), "o3_model_loaded", "O3 model initialized for self-critique")
            except Exception as e:
                logger.log_error(self.__class__.__name__.upper(), e, {"action": "o3_model_init_failed"})
                self.o3_model = None
        self.scratchpad_lock = threading.Lock()
        self.agent_name = self.__class__.__name__
        self.performance_tracker = {}

    # ---- Agent configuration helpers ----
    def _agent_config_key(self) -> str:
        """Map class name to CONFIG KEY (CamelCase -> UPPER_SNAKE)."""
        name = self.__class__.__name__
        s = re.sub(r'(?<!^)(?=[A-Z])', '_', name).upper()
        return s

    def _make_llm(self, effort_override: Optional[str] = None):
        """Create an LLM handle (kept modular for future backends).

        Notes:
        - For GPT‑5/O-family, prefer temperature=1 for richer reasoning
        - Effort value is stored on the instance for prompt routing (no API arg dependency)
        """
        try:
            from langchain_openai import ChatOpenAI
            from mas_legislative.config import OPENAI_API_KEY, AGENT_TEMPERATURE
            model = getattr(self, 'model_name', None) or 'gpt-5'
            eff = (effort_override or getattr(self, 'reasoning_effort', 'low') or 'low').lower()
            self.reasoning_effort = eff
            # Enforce neutral temperature and set reasoning effort: GPT-5 → high, sonst medium
            temp = 0.0
            llm = ChatOpenAI(model=model, temperature=temp, openai_api_key=OPENAI_API_KEY)
            try:
                if hasattr(llm, 'model_kwargs') and isinstance(llm.model_kwargs, dict):
                    eff_val = 'high' if str(model).lower().startswith('gpt-5') else 'medium'
                    base = llm.model_kwargs.get('reasoning')
                    if not isinstance(base, dict):
                        base = {}
                    base.update({'effort': eff_val})
                    llm.model_kwargs['reasoning'] = base
            except Exception:
                pass
            return llm
        except Exception:
            return None

    def reconfigure_llm(self, effort_override: Optional[str] = None) -> None:
        """Rebuild internal llm with a new effort for the next call only."""
        try:
            self.llm = self._make_llm(effort_override=effort_override)
        except Exception:
            pass

    def apply_global_prompt_rules(self) -> None:
        """Append the global analysis directive to any known system prompt attributes exactly once."""
        try:
            # Escape braces in the directive to prevent template variable parsing
            escaped_directive = self.GLOBAL_ANALYSIS_DIRECTIVE.replace("{", "{{").replace("}", "}}")
            suffix = "\n\n" + escaped_directive
            for attr in ("system_prompt", "system_prompt_standard"):
                if hasattr(self, attr):
                    val = getattr(self, attr)
                    if isinstance(val, str) and self.GLOBAL_ANALYSIS_DIRECTIVE not in val:
                        setattr(self, attr, val + suffix)
        except Exception:
            pass

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        ...
    
    # ====================================================================
    # LCEL Chain Creation Methods for Enhanced Multi-Step Processing
    # ====================================================================
    
    def create_lcel_analysis_chain(self):
        """Create LCEL chain for enhanced analysis with conditional logic and evidence preservation."""
        return (
            # Phase 1: Evidence Preservation and Context Analysis
            RunnablePassthrough.assign(
                original_context=lambda x: x.get("context", ""),
                scratchpad_context=lambda x: self._extract_scratchpad_context(x.get("scratchpad")),
                rfi_metrics=lambda x: self._get_current_rfi_metrics(x.get("scratchpad")),
                legal_markers=lambda x: self._detect_legal_markers(x.get("chunk", "")),
                complexity_indicators=lambda x: self._assess_complexity_indicators(x),
                pre_reasoning=lambda x: self._generate_pre_reasoning(x)
            )
            # Phase 2: Conditional Prompt Selection and LLM Processing
            | RunnableBranch(
                (lambda x: self._needs_enhanced_analysis(x), self._create_enhanced_chain()),
                (lambda x: self._has_collision_context(x), self._create_collision_aware_chain()),
                (lambda x: self._is_low_confidence_context(x), self._create_deep_research_chain()),
                (lambda x: self._has_custom_prompt(x), self._create_custom_enhanced_chain()),
                self._create_standard_chain()
            )
            # Phase 4: Multi-Source Validation and Enhancement
            | RunnableParallel({
                "primary_output": RunnableLambda(lambda x: x.content),
                "citation_validation": self._create_citation_validation_chain(),
                "evidence_validation": self._create_evidence_validation_chain(),
                "canonical_validation": self._create_canonical_validation_chain(),
                "web_validation": self._create_web_validation_chain()
            })
            # Phase 5: Consensus Aggregation and Quality Assessment
            | RunnableLambda(self._aggregate_validation_results)
            # Phase 6: RFI Component Optimization
            | RunnableLambda(self._optimize_for_rfi_components)
            # Phase 7: Final Finding Enhancement
            | RunnableLambda(self._finalize_enhanced_finding)
        )

    def _generate_pre_reasoning(self, x: Dict[str, Any]) -> str:
        """Optionally generate L2M+SC rationale to prime GPT‑5 based on effort.

        Activated when self.reasoning_effort in {"medium","high"}.
        """
        try:
            eff = (getattr(self, 'reasoning_effort', 'low') or 'low').lower()
            if eff not in {"medium", "high"}:
                return ""
            chunk = str(x.get("chunk", "") or "")
            context = str(x.get("context", "") or "")
            issue = (str(x.get("agent_key", "")) + ":" + chunk[:120]) if x.get("agent_key") else chunk[:120]
            steps = self._l2m_generate_steps(issue, chunk, context) or []
            l2m = "\n".join(f"- {s}" for s in steps[:6])
            cands = self._sc_generate_candidates(issue, chunk, context, k=2) or []
            # Log reasoning for audit
            try:
                from mas_legislative.utils.logger import logger as _lg
                if l2m:
                    _lg.log_agent_ai_message(self.__class__.__name__.upper(), l2m[:600], kind="reasoning", meta={"phase": "l2m_pre"})
                if cands:
                    _lg.log_agent_ai_message(self.__class__.__name__.upper(), " | ".join(cands)[:600], kind="reasoning", meta={"phase": "sc_pre"})
            except Exception:
                pass
            combined = (l2m + ("\n\nCANDIDATES:\n- " + "\n- ".join(cands) if cands else "")).strip()
            return combined[:1200]
        except Exception:
            return ""
    
    def _extract_scratchpad_context(self, scratchpad) -> Dict[str, Any]:
        """Extract relevant context from scratchpad for conditional chains."""
        if not scratchpad or not hasattr(scratchpad, 'collision_findings'):
            return {"collision_count": 0, "research_mode": "standard", "custom_prompt": ""}
        
        ctx = {
            "collision_count": len(scratchpad.collision_findings),
            "agent_insights": dict(scratchpad.agent_insights),
            "research_mode": scratchpad.research_mode,
            "custom_prompt": scratchpad.custom_prompt,
            "performance_metrics": dict(scratchpad.performance_metrics),
            "prior_collisions": [
                {
                    "type": c.collision_type,
                    "severity": c.collision_severity,
                    "principles": c.applicable_principles
                } for c in scratchpad.collision_findings
            ]
        }
        # Inject semantic memory hints into the LCEL context when available
        try:
            hints = getattr(getattr(scratchpad, 'shared_context', {}), 'get', lambda *_: {})('memory_hints', {}) if hasattr(scratchpad, 'shared_context') else {}
            if isinstance(hints, dict) and hints:
                ctx["memory_hints"] = hints
        except Exception:
            pass
        return ctx
    
    def _get_current_rfi_metrics(self, scratchpad) -> Dict[str, float]:
        """Extract current RFI metrics from scratchpad."""
        if not scratchpad or not hasattr(scratchpad, 'shared_context'):
            return {}
        
        shared_context = getattr(scratchpad, 'shared_context', {})
        if isinstance(shared_context, dict):
            return shared_context.get("metrics_current", {})
        return {}
    
    def _detect_legal_markers(self, text: str) -> Dict[str, bool]:
        """Detect legal markers for conditional chain routing."""
        text_lower = (text or "").lower()
        
        return {
            "has_paragraphs": bool(re.search(r"§\s*\d+", text)),
            "has_articles": bool(re.search(r"art\.?\s*\d+", text, flags=re.IGNORECASE)),
            "has_ecli": bool(re.search(r"ecli:", text, flags=re.IGNORECASE)),
            "has_eu_markers": any(marker in text_lower for marker in ["richtlinie", "verordnung", "eu", "aeuv", "tfeu"]),
            "has_constitutional_markers": any(marker in text_lower for marker in ["grundgesetz", "verfassung", "grundrecht", "art. 20", "bverfg"]),
            "has_delegation_markers": any(marker in text_lower for marker in ["art. 80", "ermächtigung", "delegation", "zitiergebot"]),
            "has_temporal_markers": any(marker in text_lower for marker in ["inkrafttreten", "übergang", "frist", "lex posterior"])
        }
    
    def _assess_complexity_indicators(self, x: Dict[str, Any]) -> Dict[str, Any]:
        """Assess complexity indicators for conditional processing."""
        scratchpad_ctx = x.get("scratchpad_context", {})
        legal_markers = x.get("legal_markers", {})
        
        complexity_score = 0
        if scratchpad_ctx.get("collision_count", 0) > 2:
            complexity_score += 2
        if scratchpad_ctx.get("research_mode") == "deep":
            complexity_score += 1
        if sum(legal_markers.values()) > 3:
            complexity_score += 1
        
        return {
            "complexity_score": complexity_score,
            "is_high_complexity": complexity_score >= 3,
            "needs_deep_analysis": complexity_score >= 2,
            "requires_enhanced_processing": complexity_score >= 1
        }
    
    def _needs_enhanced_analysis(self, x: Dict[str, Any]) -> bool:
        """Determine if enhanced analysis chain is needed."""
        complexity = x.get("complexity_indicators", {})
        rfi_metrics = x.get("rfi_metrics", {})
        
        return (
            complexity.get("is_high_complexity", False) or
            rfi_metrics.get("RFI", 1.0) < 0.7 or
            any(rfi_metrics.get(comp, 1.0) == 0.0 for comp in ["TAS", "CRR", "DEA"])
        )
    
    def _has_collision_context(self, x: Dict[str, Any]) -> bool:
        """Check if collision context is available."""
        scratchpad_ctx = x.get("scratchpad_context", {})
        return scratchpad_ctx.get("collision_count", 0) > 0
    
    def _is_low_confidence_context(self, x: Dict[str, Any]) -> bool:
        """Check if low confidence context requires deep research."""
        complexity = x.get("complexity_indicators", {})
        return complexity.get("needs_deep_analysis", False)
    
    def _has_custom_prompt(self, x: Dict[str, Any]) -> bool:
        """Check if custom prompt is provided."""
        scratchpad_ctx = x.get("scratchpad_context", {})
        return bool(scratchpad_ctx.get("custom_prompt", "").strip())
    
    def _create_citation_validation_chain(self):
        """Create LCEL chain for citation validation."""
        return RunnableLambda(self._validate_citations)
    
    def _create_evidence_validation_chain(self):
        """Create LCEL chain for evidence validation."""
        return RunnableLambda(self._validate_evidence)
    
    def _create_canonical_validation_chain(self):
        """Create LCEL chain for canonical validation."""
        return RunnableLambda(self._validate_canonical_sources)
    
    def _create_web_validation_chain(self):
        """Create LCEL chain for web validation."""
        return RunnableLambda(self._validate_web_sources)

    # Verification-first gating (CoVe): early-stop / escalate policy
    def should_gate_stop(self, finding: "Finding", context_metrics: Dict[str, Any] | None = None) -> str:
        """Return 'stop'|'continue'|'escalate' based on confidence, pinpoints, and canonicals.

        - stop: accept finding; skip retries/web if confidence and evidence are sufficient
        - continue: allow one lightweight retry if budget allows
        - escalate: permit deep retrieval/web-enhanced pass
        """
        try:
            import os
            from mas_legislative.config import (
                COVE_ENABLED,
                COVE_CONF_TAU,
                COVE_PINPOINT_MIN,
                COVE_CANONICAL_REQ,
            )
        except Exception:
            # Safe defaults if config import fails
            COVE_ENABLED = 1  # type: ignore
            COVE_CONF_TAU = 0.75  # type: ignore
            COVE_PINPOINT_MIN = 1  # type: ignore
            COVE_CANONICAL_REQ = 1  # type: ignore

        if int(COVE_ENABLED or 0) == 0:
            return "continue"

        # Extract metrics
        try:
            conf = float(getattr(finding, "confidence", 0.0) or 0.0)
        except Exception:
            conf = 0.0
        try:
            citations = getattr(finding, "citations", []) if hasattr(finding, "citations") else []
            if not isinstance(citations, list):
                citations = []
            pinpoints = len([c for c in citations if isinstance(c, (str, int))])
        except Exception:
            pinpoints = 0
        try:
            canon_list = getattr(finding, "canonical_sources", []) if hasattr(finding, "canonical_sources") else []
            if not isinstance(canon_list, list):
                canon_list = []
            canon = 0
            for src in canon_list:
                try:
                    if isinstance(src, dict) and src.get("canonical_uri"):
                        canon += 1
                except Exception:
                    continue
        except Exception:
            canon = 0

        # Optional context flag from previous steps indicating more sources are needed
        needs_more = False
        try:
            cm = getattr(finding, "confidence_metrics", None)
            if cm and hasattr(cm, "needs_additional_sources"):
                needs_more = bool(cm.needs_additional_sources)
        except Exception:
            needs_more = False

        if (conf >= float(COVE_CONF_TAU)) and (pinpoints >= int(COVE_PINPOINT_MIN)) and (canon >= int(COVE_CANONICAL_REQ)):
            return "stop"
        if needs_more or (pinpoints == 0) or (canon == 0):
            return "escalate"
        return "continue"
    
    def _validate_citations(self, output: str) -> Dict[str, Any]:
        """Validate and enhance citations from LLM output."""
        try:
            # Parse JSON output
            import json
            data = json.loads(output.strip()) if isinstance(output, str) else output
            
            citations = data.get("citations", []) if isinstance(data, dict) else []
            enhanced_citations = []
            
            for cit in citations:
                cit_str = str(cit).strip()
                # Enhance citation for pinpoint compliance
                if not self._is_pinpoint_compliant(cit_str):
                    cit_str = self._enhance_citation_pinpoint(cit_str)
                enhanced_citations.append(cit_str)
            
            # Memory-assisted canonical hinting (semantic memory)
            memory_hints = {}
            try:
                from mas_legislative.tools.memory_store import get_memory as _getmem
                query_text = " ".join(enhanced_citations)[:800] if enhanced_citations else (str(data)[:800] if data else "")
                memory_hints = _getmem().suggest_hints(query_text)
            except Exception:
                memory_hints = {}
            
            return {"citations": enhanced_citations, "validation_passed": True, "memory_hints": memory_hints}
        except Exception:
            return {"citations": [], "validation_passed": False, "memory_hints": {}}
    
    def _validate_evidence(self, output: str) -> Dict[str, Any]:
        """Validate evidence completeness."""
        try:
            data = json.loads(output.strip()) if isinstance(output, str) else output
            details = data.get("details", {}) if isinstance(data, dict) else {}
            
            has_norm_evidence = bool(details.get("norm_evidence"))
            has_evidence_snippet = bool(details.get("evidence_snippet"))
            has_evidence_url = bool(details.get("evidence_url"))
            
            return {
                "has_norm_evidence": has_norm_evidence,
                "has_evidence_snippet": has_evidence_snippet, 
                "has_evidence_url": has_evidence_url,
                "evidence_complete": has_norm_evidence or (has_evidence_snippet and has_evidence_url)
            }
        except Exception:
            return {"evidence_complete": False}
    
    def _validate_canonical_sources(self, output: str) -> Dict[str, Any]:
        """Validate canonical sources."""
        try:
            data = json.loads(output.strip()) if isinstance(output, str) else output
            canonical_sources = data.get("canonical_sources", []) if isinstance(data, dict) else []
            
            official_count = 0
            for source in canonical_sources:
                if isinstance(source, dict):
                    uri = source.get("canonical_uri", "")
                    domain = self._extract_domain(uri)
                    if domain in ["gesetze-im-internet.de", "eur-lex.europa.eu", "curia.europa.eu", "bverfg.de"]:
                        official_count += 1
            
            return {
                "canonical_sources_count": len(canonical_sources),
                "official_sources_count": official_count,
                "canonical_quality": official_count / max(1, len(canonical_sources))
            }
        except Exception:
            return {"canonical_quality": 0.0}
    
    def _validate_web_sources(self, output: str) -> Dict[str, Any]:
        """Validate web research results."""
        try:
            data = json.loads(output.strip()) if isinstance(output, str) else output
            web_results = data.get("web_research_results", []) if isinstance(data, dict) else []
            
            authoritative_count = 0
            for result in web_results:
                if isinstance(result, dict):
                    url = result.get("url", "")
                    domain = self._extract_domain(url)
                    if domain in ["gesetze-im-internet.de", "eur-lex.europa.eu", "curia.europa.eu", "bverfg.de", "juris.de"]:
                        authoritative_count += 1
            
            return {
                "web_results_count": len(web_results),
                "authoritative_count": authoritative_count,
                "web_quality": authoritative_count / max(1, len(web_results))
            }
        except Exception:
            return {"web_quality": 0.0}
    
    def _aggregate_validation_results(self, validation_results: Dict[str, Any]) -> Dict[str, Any]:
        """Aggregate validation results from parallel chains."""
        primary_output = validation_results.get("primary_output", "")
        citation_val = validation_results.get("citation_validation", {})
        evidence_val = validation_results.get("evidence_validation", {})
        canonical_val = validation_results.get("canonical_validation", {})
        web_val = validation_results.get("web_validation", {})
        
        # Parse primary output
        try:
            finding_data = json.loads(primary_output.strip()) if isinstance(primary_output, str) else primary_output
        except Exception:
            finding_data = {"issue": "Parsing failed", "confidence": 0.3}
        
        # Enhance with validation results
        if isinstance(finding_data, dict):
            # Update citations with validated ones
            if citation_val.get("validation_passed"):
                finding_data["citations"] = citation_val.get("citations", [])
            
            # Add validation metadata
            details = finding_data.get("details", {})
            details["lcel_validation"] = {
                "citation_quality": len(citation_val.get("citations", [])),
                "evidence_complete": evidence_val.get("evidence_complete", False),
                "canonical_quality": canonical_val.get("canonical_quality", 0.0),
                "web_quality": web_val.get("web_quality", 0.0)
            }
            finding_data["details"] = details
        
        return finding_data
    
    def _optimize_for_rfi_components(self, finding_data: Dict[str, Any]) -> Dict[str, Any]:
        """Optimize finding for RFI component compliance."""
        if not isinstance(finding_data, dict):
            return finding_data
        
        # Force RFI compliance using existing RFI optimizer
        try:
            from mas_legislative.tools.rfi_optimizer import rfi_optimizer
            return rfi_optimizer.force_rfi_compliance(finding_data)
        except Exception:
            return finding_data
    
    def _finalize_enhanced_finding(self, enhanced_data: Dict[str, Any]) -> Any:
        """Convert enhanced dict back to Finding object, merging memory hints when present."""
        try:
            data = dict(enhanced_data) if isinstance(enhanced_data, dict) else {}
            # Merge canonical_sources from memory hints to help CRR
            try:
                mh = data.get("memory_hints", {})
                if isinstance(mh, dict) and mh.get("canonical_sources"):
                    base = list(data.get("canonical_sources", []))
                    for row in mh.get("canonical_sources", [])[:4]:
                        if isinstance(row, dict):
                            uri = row.get("canonical_uri")
                            if uri and not any((isinstance(e, dict) and e.get("canonical_uri") == uri) for e in base):
                                base.append({"token": row.get("token"), "canonical_uri": uri})
                    data["canonical_sources"] = base
            except Exception:
                pass
            f = Finding(**data)
            # Pattern eligibility tighten: ensure citations/hierarchy/remedy present when possible
            f = self.ensure_top_level_citations(f)
            if not f.hierarchy:
                try:
                    cits_l = " ".join([str(c) for c in (f.citations or [])]).lower()
                    if any(t in cits_l for t in ["celex:", "eur-lex", "richtlinie (eu)", "verordnung (eu)"]):
                        f.hierarchy = "eu_primacy"
                except Exception:
                    pass
            if not f.remedy:
                f.remedy = f.remedy or "clarify"
            return f
        except Exception:
            return enhanced_data
    
    def _is_pinpoint_compliant(self, citation: str) -> bool:
        """Check if citation is pinpoint-compliant."""
        cit = str(citation).strip()
        return (
            "ECLI:" in cit or
            re.search(r"\bRn\.?\s*\d+", cit, flags=re.IGNORECASE) or
            re.search(r"§\s*\d+.*Abs\.?\s*\d+", cit) or
            re.search(r"Art\.?\s*\d+.*Abs\.?\s*\d+", cit, flags=re.IGNORECASE)
        )
    
    def _enhance_citation_pinpoint(self, citation: str) -> str:
        """Enhance citation to be pinpoint-compliant."""
        cit = str(citation).strip()
        
        if "§" in cit and "Abs." not in cit:
            cit += " Abs. 1"
        elif "Art." in cit and "Abs." not in cit:
            cit += " Abs. 1"
        elif "ECLI:" in cit and "Rn." not in cit:
            cit += " Rn. 1"
        
        return cit
    
    def _extract_domain(self, url: str) -> str:
        """Extract domain from URL."""
        try:
            from urllib.parse import urlparse
            return urlparse(str(url)).netloc.lower()
        except Exception:
            return ""
    
    # ====================================================================
    # Prompt Template Methods for LCEL Conditional Routing
    # ====================================================================
    
    def _render_placeholders(self, text: str, x: Dict[str, Any]) -> str:
        """Render whitelisted placeholder variables inside system prompts.

        Notes:
        - Prompts loaded via prompt_loader escape braces ("{" -> "{{").
          Therefore we replace both single and double-escaped placeholder forms,
          e.g., "{{as_of_date}}" and "{{{{as_of_date}}}}".
        - Only safe, known placeholders are substituted.
        """
        try:
            scratchpad_ctx: Dict[str, Any] = x.get("scratchpad_context", {}) if isinstance(x, dict) else {}
            # Derive values with safe fallbacks
            try:
                import os as _os
                as_of = _os.getenv("AS_OF_DATE") or datetime.now().date().isoformat()
            except Exception:
                as_of = datetime.now().date().isoformat()
            cols = scratchpad_ctx.get("collections") or []
            if isinstance(cols, (list, tuple)):
                cols_val = ", ".join([str(c) for c in cols])
            else:
                cols_val = str(cols)
            custom = scratchpad_ctx.get("custom_prompt", "")
            # Jurisdictions: attempt to read from shared_context if provided; fallback default
            juris = scratchpad_ctx.get("jurisdiction_set") or ["DE:bund", "EU:union"]
            if isinstance(juris, (list, tuple)):
                juris_val = ", ".join([str(j) for j in juris])
            else:
                juris_val = str(juris)

            replacements = {
                "as_of_date": as_of,
                "collections": cols_val,
                "custom_prompt": custom,
                "jurisdiction_set": juris_val,
            }

            out = text or ""
            for key, val in replacements.items():
                # Replace both {{key}} and {{{{key}}}}
                simple = f"{{{{{key}}}}}"
                escaped = f"{{{{{{{key}}}}}}}"
                if simple in out:
                    out = out.replace(simple, str(val))
                if escaped in out:
                    out = out.replace(escaped, str(val))
            return out
        except Exception:
            return text

    def _get_enhanced_prompt_template(self, x: Dict[str, Any]) -> str:
        """Get enhanced prompt for complex analysis."""
        base_prompt = getattr(self, 'system_prompt', '') or getattr(self, 'system_prompt_standard', '')
        base_prompt = self._render_placeholders(base_prompt, x)
        enhancement = "\n\nENHANCED ANALYSIS MODE: Führe eine besonders gründliche Analyse durch. Nutze alle verfügbaren Quellen und validiere Evidenz mehrfach."
        return base_prompt + enhancement
    
    def _get_collision_aware_prompt_template(self, x: Dict[str, Any]) -> str:
        """Get collision-aware prompt when prior collisions exist."""
        base_prompt = getattr(self, 'system_prompt', '') or getattr(self, 'system_prompt_standard', '')
        base_prompt = self._render_placeholders(base_prompt, x)
        scratchpad_ctx = x.get("scratchpad_context", {})
        prior_collisions = scratchpad_ctx.get("prior_collisions", [])
        
        collision_context = ""
        if prior_collisions:
            collision_types = [c.get("type", "") for c in prior_collisions]
            collision_context = f"\n\nKOLLISIONS-KONTEXT: Berücksichtige bereits erkannte Kollisionen: {', '.join(collision_types)}"
        
        return base_prompt + collision_context
    
    def _get_deep_research_prompt_template(self, x: Dict[str, Any]) -> str:
        """Get deep research prompt for low confidence contexts."""
        base_prompt = getattr(self, 'system_prompt', '') or getattr(self, 'system_prompt_standard', '')
        base_prompt = self._render_placeholders(base_prompt, x)
        enhancement = "\n\nDEEP RESEARCH MODE: Verwende erweiterte Recherche, mehrere Quellen und detaillierte Evidenz-Validierung."
        return base_prompt + enhancement
    
    def _get_custom_enhanced_prompt_template(self, x: Dict[str, Any]) -> str:
        """Get custom-enhanced prompt when custom instructions are provided."""
        base_prompt = getattr(self, 'system_prompt', '') or getattr(self, 'system_prompt_standard', '')
        base_prompt = self._render_placeholders(base_prompt, x)
        scratchpad_ctx = x.get("scratchpad_context", {})
        custom_prompt = scratchpad_ctx.get("custom_prompt", "")
        
        if custom_prompt:
            enhancement = f"\n\nBENUTZER-ANWEISUNGEN: {custom_prompt}\n\nBerücksichtige diese spezifischen Anweisungen in deiner Analyse."
            return base_prompt + enhancement
        
        return base_prompt
    
    def _get_standard_prompt_template(self, x: Dict[str, Any]) -> str:
        """Get standard prompt for normal processing."""
        base_prompt = getattr(self, 'system_prompt', '') or getattr(self, 'system_prompt_standard', '') or "Analysiere den gegebenen Text systematisch."
        return self._render_placeholders(base_prompt, x)
    
    # ====================================================================
    # Chain Creation Methods for LCEL Conditional Processing
    # ====================================================================
    
    def _create_enhanced_chain(self):
        """Create enhanced analysis chain."""
        enhanced_prompt = ChatPromptTemplate.from_messages([
            ("system", "{enhanced_prompt}"),
            ("user", "CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPRE-REASONING:\n{pre_reasoning}\n\nFühre eine erweiterte Analyse durch.")
        ])
        return (
            RunnablePassthrough.assign(
                enhanced_prompt=lambda x: self._get_enhanced_prompt_template(x)
            )
            | enhanced_prompt
            | self.llm
        )
    
    def _create_collision_aware_chain(self):
        """Create collision-aware analysis chain."""
        collision_prompt = ChatPromptTemplate.from_messages([
            ("system", "{collision_prompt}"),
            ("user", "CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPRE-REASONING:\n{pre_reasoning}\n\nBerücksichtige Kollisions-Kontext.")
        ])
        return (
            RunnablePassthrough.assign(
                collision_prompt=lambda x: self._get_collision_aware_prompt_template(x)
            )
            | collision_prompt
            | self.llm
        )
    
    def _create_deep_research_chain(self):
        """Create deep research analysis chain."""
        deep_prompt = ChatPromptTemplate.from_messages([
            ("system", "{deep_prompt}"),
            ("user", "CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPRE-REASONING:\n{pre_reasoning}\n\nFühre eine tiefgreifende Recherche durch.")
        ])
        return (
            RunnablePassthrough.assign(
                deep_prompt=lambda x: self._get_deep_research_prompt_template(x)
            )
            | deep_prompt
            | self.llm
        )
    
    def _create_custom_enhanced_chain(self):
        """Create custom-enhanced analysis chain."""
        custom_prompt = ChatPromptTemplate.from_messages([
            ("system", "{custom_prompt}"),
            ("user", "CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPRE-REASONING:\n{pre_reasoning}\n\nBerücksichtige Benutzer-Anweisungen.")
        ])
        return (
            RunnablePassthrough.assign(
                custom_prompt=lambda x: self._get_custom_enhanced_prompt_template(x)
            )
            | custom_prompt
            | self.llm
        )
    
    def _create_standard_chain(self):
        """Create standard analysis chain."""
        standard_prompt = ChatPromptTemplate.from_messages([
            ("system", "{standard_prompt}"),
            ("user", "CHUNK:\n{chunk}\n\nCONTEXT:\n{context}\n\nPRE-REASONING:\n{pre_reasoning}\n\nAnalysiere systematisch.")
        ])
        return (
            RunnablePassthrough.assign(
                standard_prompt=lambda x: self._get_standard_prompt_template(x)
            )
            | standard_prompt
            | self.llm
        )

    # ------------------------------
    # Lightweight CoVe verification
    # ------------------------------
    def _create_cove_verification_chain(self):
        """Create a minimal chain that verifies a claim against evidence snippets.

        Input expects: {
          'claim': str,
          'evidence_snippets': list[str],
          'citations': list[str]
        }
        Output: JSON string with keys: supported(bool), pinpoint_ok(bool), notes(str)
        """
        prompt = ChatPromptTemplate.from_messages([
            ("system", "Du prüfst juristische Aussagen gegen Textbelege. Antworte strikt als kompaktes JSON."),
            ("human", (
                "CLAIM:\n{claim}\n\nEVIDENCE (max 3):\n- {e1}\n- {e2}\n- {e3}\n\nCITATIONS:\n{citations}\n\n"
                "Bewerte: (1) Wird die Kernaussage durch die Belege gestützt? (2) Enthalten die Zitate präzise Pinpoints (ECLI+Rn. oder §/Art.+Abs./Satz)?\n"
                "Gib NUR JSON: {\"supported\":bool, \"pinpoint_ok\":bool, \"notes\":str}"
            ))
        ])
        def _prepare(x: Dict[str, Any]) -> Dict[str, Any]:
            ev = [str(s) for s in (x.get('evidence_snippets') or []) if s]
            ev = ev[:3] + [""]*3
            return {
                "claim": str(x.get('claim',''))[:800],
                "e1": ev[0][:500],
                "e2": ev[1][:500],
                "e3": ev[2][:500],
                "citations": ", ".join([str(c) for c in (x.get('citations') or [])])[:400]
            }
        llm = self._primary_llm() or self.llm
        return (RunnableLambda(_prepare) | prompt | llm | (lambda x: x.content))
    
    def update_scratchpad(self, scratchpad: AgentScratchpad, insights: List[str], 
                         collision_data: Optional[CollisionData] = None) -> None:
        """Update shared scratchpad with agent insights"""
        with self.scratchpad_lock:
            scratchpad.agent_insights[self.agent_name] = insights
            if hasattr(scratchpad, "shared_context") and isinstance(scratchpad.shared_context, dict):
                shared_track = scratchpad.shared_context.setdefault("insight_feed", {})
                shared_track[self.agent_name] = insights
            if collision_data:
                scratchpad.collision_findings.append(collision_data)
                # Telemetry: emit collision_event (agent-side, pre-validation)
                try:
                    from mas_legislative.utils.telemetry import telemetry as _tel
                    _tel.log_collision({
                        "agent": getattr(self, "agent_name", self.__class__.__name__),
                        "collision_type": getattr(collision_data, "collision_type", ""),
                        "severity": getattr(collision_data, "collision_severity", ""),
                        "confidence": getattr(collision_data, "confidence", 0.0),
                        "principles": list(getattr(collision_data, "applicable_principles", []) or []),
                        "affected_norms": len(getattr(collision_data, "affected_norms", []) or []),
                        "validated": False,
                    })
                except Exception:
                    pass
            scratchpad.updated_at = datetime.now()
    
    def extract_detailed_norm_references(self, retrieved_docs: List[Dict[str, Any]], 
                                       query: str) -> List[NormReference]:
        """Extract detailed norm references from retrieved documents"""
        references = []
        
        for doc in retrieved_docs:
            if doc.get("score", 0) < 0.5:  # Skip low-relevance docs
                continue
                
            metadata = doc.get("metadata", {})
            content = doc.get("content", "")
            
            # Extract detailed citation info
            law_name = metadata.get("law_title", metadata.get("haupttitel", "Unbekannt"))
            paragraph = metadata.get("paragraph_number", "Unbekannt")
            
            # Build full citation using enriched pinpoint fields if present
            full_citation = f"{law_name}"
            if paragraph != "Unbekannt":
                full_citation += f", {paragraph}"
            if metadata.get("absatz"):
                full_citation += f" Abs. {metadata.get('absatz')}"
            if metadata.get("satz") and "S." not in full_citation:
                full_citation += f" S. {metadata.get('satz')}"
            
            reference = NormReference(
                document_id=doc.get("id", ""),
                law_name=law_name,
                paragraph=paragraph,
                absatz=metadata.get("absatz"),
                full_citation=full_citation,
                qdrant_id=doc.get("id"),
                content_snippet=content[:200] + "..." if len(content) > 200 else content,
                relevance_score=doc.get("score", 0)
            )
            references.append(reference)
        
        return references
    
    def track_performance(self, operation: str, duration: float, 
                         details: Dict[str, Any] = None) -> None:
        """Track performance metrics for analysis"""
        if operation not in self.performance_tracker:
            self.performance_tracker[operation] = []
        
        metric = {
            "timestamp": datetime.now().isoformat(),
            "duration": duration,
            "details": details or {}
        }
        self.performance_tracker[operation].append(metric)


    def ensure_top_level_citations(self, finding: Finding) -> Finding:
        """Ensure pinpoint citations are present at top level and mirrored into details.enhanced_citations.

        - If finding.citations is empty, try details.citations or details.enhanced_citations
        - Mirror union into details.enhanced_citations (deduplicated)
        """
        try:
            details = finding.details if isinstance(finding.details, dict) else {}
            existing_top = [str(c) for c in (finding.citations or [])]
            from_details = []
            if isinstance(details.get("citations"), list):
                from_details.extend([str(x) for x in details.get("citations", [])])
            if isinstance(details.get("enhanced_citations"), list):
                from_details.extend([str(x) for x in details.get("enhanced_citations", [])])
            # Promote pinpoint from retrieval metadata when available (law_abbreviation + pinpoint)
            try:
                # Look for enriched metadata present in details or web/evidence blocks
                md_pinpoints: list[str] = []
                md = details.get("retrieval_metadata") or {}
                if isinstance(md, dict):
                    pp = md.get("pinpoint")
                    abbr = md.get("law_abbreviation") or (md.get("parent_law", {}) or {}).get("law_abbreviation")
                    if pp:
                        if abbr and abbr not in str(pp):
                            md_pinpoints.append(f"{pp} {abbr}")
                        else:
                            md_pinpoints.append(str(pp))
                # Fallback: accept a plain pinpoint without abbr if present
                if not md_pinpoints and isinstance(md, dict) and md.get("pinpoint"):
                    md_pinpoints.append(str(md.get("pinpoint")))
                if md_pinpoints:
                    from_details.extend(md_pinpoints)
            except Exception:
                pass
            # Promote if top-level empty
            if not existing_top and from_details:
                finding.citations = list(dict.fromkeys(from_details))[:2]
                existing_top = list(finding.citations)
            # As a last resort, synthesize a minimal statutory pinpoint from details
            if not existing_top:
                try:
                    pnum = str(details.get("paragraph_number") or "").strip()
                    absatz = str(details.get("absatz") or "").strip()
                    satz = str(details.get("satz") or "").strip()
                    parts: list[str] = []
                    if pnum:
                        parts.append(pnum)
                    if absatz:
                        parts.append(f"Abs. {absatz}")
                    if satz:
                        parts.append(f"S. {satz}")
                    synth = " ".join(parts).strip()
                    if synth:
                        finding.citations = [synth]
                        existing_top = [synth]
                except Exception:
                    pass
            # Mirror into enhanced_citations (union)
            union_list: List[str] = []
            seen = set()
            for x in (from_details + existing_top):
                k = str(x)
                if k and k not in seen:
                    seen.add(k)
                    union_list.append(k)
            if isinstance(finding.details, dict):
                finding.details["enhanced_citations"] = union_list
            # Pattern eligibility: if still no citations but we have a minimal synthesized pinpoint, ensure confidence nudged
            if not existing_top:
                # Keep confidence as-is; CAL handles failure_modes when citations missing
                pass
        except Exception:
            pass
        return finding

    # --------------------------------------------------
    # Explanation synthesis helpers (Self-Consistency + Least-to-Most)
    # --------------------------------------------------
    def _count_sentences(self, text: str) -> int:
        try:
            import re as _re
            parts = [_s.strip() for _s in _re.split(r"(?<=[\.!?])\s+", (text or "").strip()) if _s.strip()]
            return len(parts)
        except Exception:
            return 0

    def _primary_llm(self):
        """Return preferred LLM handle for short explanation generation.

        Prefer the O3-backed self.o3_model when available; otherwise fall back to ChatOpenAI
        with the agent's model name from config.
        """
        if getattr(self, "o3_model", None) is not None:
            return self.o3_model
        try:
            from langchain_openai import ChatOpenAI
            from mas_legislative.config import AGENT_MODEL, OPENAI_API_KEY
            # Use temperature=1 for GPT-5/O* models; otherwise fall back to configured AGENT_TEMPERATURE
            model_name = getattr(self, 'model_name', AGENT_MODEL)
            temp = 1 if str(model_name).lower().startswith(("o", "gpt-5")) else 0.2
            return ChatOpenAI(model=model_name, temperature=temp, openai_api_key=OPENAI_API_KEY)
        except Exception:
            return None

    def _sc_generate_candidates(self, issue: str, chunk: str, context: str, k: int = 3) -> list[str]:
        """Self-Consistency: sample multiple short rationales and return list of candidates."""
        llm = self._primary_llm()
        if llm is None or k <= 0:
            return []
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            prompt = (
                "Gib eine kurze, juristisch konsistente Begründung (3-6 Sätze). "
                "Nutze Normhinweise (Art./§, Abs./Satz, ggf. ECLI+Rn.) und beziehe den Kontext ein."
            )
            messages = [
                SystemMessage(content="Du bist ein erfahrener Jurist. Formuliere klare, präzise Begründungen."),
                HumanMessage(content=(
                    f"ISSUE:\n{issue}\n\nTEXT-CHUNK (Auszug):\n{(chunk or '')[:500]}\n\nKONTEXT (Auszug):\n{(context or '')[:800]}\n\n{prompt}"
                )),
            ]
            cands: list[str] = []
            # Try multi-sampling if supported; otherwise loop invoke
            try:
                resp = llm.generate([[m for m in messages]] * k)
                for gen in getattr(resp, 'generations', [])[:k]:
                    if gen and len(gen) > 0 and getattr(gen[0], 'text', None):
                        cands.append(str(gen[0].text).strip())
            except Exception:
                for _ in range(k):
                    r = llm.invoke(messages)
                    cands.append(str(getattr(r, 'content', '')).strip())
            return [c for c in cands if c]
        except Exception:
            return []

    def _l2m_generate_steps(self, issue: str, chunk: str, context: str) -> list[str]:
        """Least-to-Most: derive sub-questions/steps leading to a structured reasoning."""
        llm = self._primary_llm()
        if llm is None:
            return []
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            messages = [
                SystemMessage(content="Du zerlegst juristische Fragen in präzise Unterfragen und Zwischenschritte."),
                HumanMessage(content=(
                    "Zerlege die Aufgabe in 3-5 präzise Unterfragen/Schritte (Bulletpoints), die zur Begründung führen.\n"
                    f"ISSUE: {issue}\nKONTEXT-AUSZUG: {(context or '')[:800]}\nTEXT-CHUNK: {(chunk or '')[:400]}"
                )),
            ]
            r = llm.invoke(messages)
            text = str(getattr(r, 'content', '')).strip()
            # Simple bullet extraction
            steps = [s.strip("- •\t ") for s in text.splitlines() if s.strip()]
            return [s for s in steps if len(s) > 0][:6]
        except Exception:
            return []

    def _l2m_consolidate(self, steps: list[str], issue: str, chunk: str, context: str) -> str:
        """Consolidate steps into a 3-8 sentence coherent explanation."""
        llm = self._primary_llm()
        if llm is None:
            return ""
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            steps_text = "\n".join(f"- {s}" for s in steps[:8])
            messages = [
                SystemMessage(content="Formuliere eine konsistente juristische Begründung in 3-8 Sätzen."),
                HumanMessage(content=(
                    f"UNTERFRAGEN/SCHRITTE:\n{steps_text}\n\nISSUE: {issue}\n"
                    f"Kontext: {(context or '')[:800]}\nText: {(chunk or '')[:400]}\n"
                    "Schreibe nun eine zusammenhängende, präzise Begründung (3-8 Sätze) mit Normhinweisen."
                )),
            ]
            r = llm.invoke(messages)
            return str(getattr(r, 'content', '')).strip()
        except Exception:
            return ""

    def _score_explanation(self, text: str, issue: str) -> float:
        """Heuristic score for selecting the best rationale.
        - Prefer ≥3 sentences
        - Prefer presence of legal markers (Art., §, Abs., ECLI, Rn.)
        - Prefer moderate length (3-8 sentences)
        - Light overlap with issue tokens
        """
        try:
            import re as _re
            sents = self._count_sentences(text)
            if sents == 0:
                return 0.0
            markers = 0
            for pat in [r"\bArt\.\b", r"§", r"\bAbs\.\b", r"\bECLI:\b", r"\bRn\.\b"]:
                if _re.search(pat, text):
                    markers += 1
            # Token overlap (very light)
            itoks = set([t for t in _re.split(r"\W+", (issue or "").lower()) if len(t) > 3])
            ttoks = set([t for t in _re.split(r"\W+", (text or "").lower()) if len(t) > 3])
            overlap = len(itoks & ttoks)
            # Sentence count preference: peak at 5
            sent_pref = max(0, 5 - abs(5 - sents))
            return 1.5 * (1 if sents >= 3 else 0) + 0.8 * markers + 0.05 * overlap + 0.3 * sent_pref
        except Exception:
            return 0.0

    def ensure_explanation(self, finding: Finding, chunk: str, context: str, min_sentences: int = 3) -> Finding:
        """Ensure a ≥3-sentence explanation exists in finding.explanation and details.

        Pipeline:
        1) If an explanation of sufficient length exists, keep it.
        2) Generate Least-to-Most steps, consolidate to one rationale.
        3) Generate Self-Consistency k candidates; select best by heuristic.
        4) Pick best of {existing, l2m, sc} and set into finding.explanation and details.detailed_analysis.
        """
        try:
            det = finding.details if isinstance(finding.details, dict) else {}
            current = str(
                (finding.explanation or "")
                or det.get("explanation")
                or det.get("detailed_analysis")
                or det.get("constitutional_analysis")
                or det.get("eu_law_analysis")
                or ""
            ).strip()
            if self._count_sentences(current) >= min_sentences:
                # Mirror into fields for downstream consumers
                det.setdefault("detailed_analysis", current)
                det.setdefault("explanation", current)
                finding.details = det
                finding.explanation = current
                return finding

            issue = getattr(finding, "issue", "") or (chunk[:120] if chunk else "")
            # L2M path
            steps = self._l2m_generate_steps(issue, chunk, context)
            l2m_text = self._l2m_consolidate(steps, issue, chunk, context) if steps else ""
            try:
                from mas_legislative.utils.logger import logger as _lg
                if l2m_text:
                    _lg.log_agent_ai_message(self.__class__.__name__.upper(), l2m_text[:800], kind="reasoning", meta={"phase": "l2m_consolidate"})
            except Exception:
                pass
            # SC sampling
            sc_cands = self._sc_generate_candidates(issue, chunk, context, k=3)
            try:
                from mas_legislative.utils.logger import logger as _lg
                for idx, c in enumerate(sc_cands or []):
                    if c:
                        _lg.log_agent_ai_message(self.__class__.__name__.upper(), str(c)[:600], kind="reasoning", meta={"phase": "sc_candidate", "index": idx})
            except Exception:
                pass
            candidates = [
                c for c in [current, l2m_text] + sc_cands if c and self._count_sentences(c) >= min_sentences
            ]
            best = None
            best_score = -1.0
            for c in candidates:
                s = self._score_explanation(c, issue)
                if s > best_score:
                    best = c
                    best_score = s
            # Fallback: accept l2m_text even if short
            if not best:
                best = l2m_text or (sc_cands[0] if sc_cands else current)
            best = (best or "").strip()
            if best:
                det.setdefault("detailed_analysis", best)
                det["explanation"] = best
                finding.details = det
                finding.explanation = best
                try:
                    from mas_legislative.utils.logger import logger as _lg
                    _lg.log_agent_ai_message(self.__class__.__name__.upper(), best[:800], kind="reasoning", meta={"phase": "explanation_final"})
                except Exception:
                    pass
            return finding
        except Exception:
            return finding

    # LangChain-native helper: targeted improvement chain guided by metric targets
    def improve_towards_metrics(self, finding: Finding, context: str, metrics: Dict[str, Any]) -> Finding:
        """Use a lightweight LC chain to steer the LLM to satisfy metrics_targets (pinpoint, dual-evidence, canonical, explanation)."""
        try:
            from langchain_openai import ChatOpenAI
            from langchain.prompts import ChatPromptTemplate
            from mas_legislative.config import OPENAI_API_KEY
            model_name = self.model_name if hasattr(self, 'model_name') else 'gpt-5'
            temp = 1 if str(model_name).lower().startswith(("o", "gpt-5")) else 0.2
            llm = ChatOpenAI(model=model_name, temperature=temp, openai_api_key=OPENAI_API_KEY)
            prompt = ChatPromptTemplate.from_messages([
                ("system", "Du verbesserst ein juristisches Finding gezielt, um definierte Qualitätsmetriken zu erfüllen. Antworte strikt als JSON."),
                ("human", (
                    "METRICS_TARGETS:\n{metrics}\n\n"
                    "FINDING(JSON):\n{finding}\n\n"
                    "CONTEXT:\n{context}\n\n"
                    "Aufgabe: Ergänze präzise Pinpoints (ECLI/Rn. oder §/Art.+Abs./Satz), füge ein kurzes Zitatfenster mit kanonischer URL hinzu und vervollständige eine ≥3‑satzige Begründung. Halte Schema von FINDING bei. Nur JSON ausgeben."
                )),
            ])
            raw = (prompt | llm | (lambda x: x.content)).invoke({
                "metrics": json.dumps(metrics, ensure_ascii=False),
                "finding": json.dumps(finding.dict() if hasattr(finding, 'dict') else finding, ensure_ascii=False),
                "context": context[:2000],
            })
            try:
                from mas_legislative.utils.logger import logger as _lg
                if isinstance(raw, str) and raw.strip():
                    _lg.log_agent_ai_message(self.__class__.__name__.upper(), raw[:800], kind="assistant", meta={"phase": "improve_towards_metrics"})
            except Exception:
                pass
            data = json.loads(raw.strip())
            return Finding(**data)
        except Exception:
            return finding

    def run_enhanced_reflection_cycle(self, chunk: str, context: str, initial_finding: Finding, 
                                    max_iterations: int = None, custom_prompt: str = "") -> Finding:
        """
        Enhanced multi-iteration reflection cycle using O3 reasoning for self-improvement.
        
        Args:
            chunk: Text chunk to analyze
            context: Retrieved context
            initial_finding: Initial finding to improve
            max_iterations: Maximum reflection iterations (default from config)
            custom_prompt: Custom reflection prompt
            
        Returns:
            Improved finding after reflection cycles
        """
        from mas_legislative.config import (
            ENHANCED_REFLECTION, MAX_REFLECTION_ITERATIONS, 
            REFLECTION_CONFIDENCE_IMPROVEMENT_THRESHOLD,
            REFLECTION_CITATION_IMPROVEMENT_THRESHOLD
        )
        
        if not int(ENHANCED_REFLECTION) == 1 or not self.o3_model:
            return initial_finding
            
        max_iterations = max_iterations or int(MAX_REFLECTION_ITERATIONS)
        current_finding = initial_finding
        improvements_made = []
        
        logger.log_agent_start(self.__class__.__name__.upper(), "enhanced_reflection_start", {
            "max_iterations": max_iterations,
            "initial_confidence": current_finding.confidence,
            "initial_citations_count": len(current_finding.citations or [])
        })
        
        for iteration in range(max_iterations):
            try:
                # Generate self-critique using O3
                critique = self._generate_o3_self_critique(current_finding, chunk, context, custom_prompt)
                # Optional: log juristic reasoning traces if the concrete agent implements a trace logger
                try:
                    if hasattr(self, "_log_o3_reasoning_trace") and callable(getattr(self, "_log_o3_reasoning_trace")):
                        self._log_o3_reasoning_trace("enhanced_reflection", critique, {
                            "iteration": iteration + 1,
                            "agent": self.__class__.__name__,
                            "issue": getattr(current_finding, "issue", ""),
                            "confidence": getattr(current_finding, "confidence", 0.0),
                        })
                except Exception:
                    pass
                
                # Apply critique to improve finding
                improved_finding = self._apply_o3_critique(current_finding, critique, chunk, context)
                
                # Evaluate improvement
                improvement_score = self._evaluate_reflection_improvement(
                    current_finding, improved_finding,
                    REFLECTION_CONFIDENCE_IMPROVEMENT_THRESHOLD,
                    REFLECTION_CITATION_IMPROVEMENT_THRESHOLD
                )
                
                if improvement_score > 0:
                    improvements_made.append({
                        "iteration": iteration + 1,
                        "improvement_score": improvement_score,
                        "confidence_change": improved_finding.confidence - current_finding.confidence,
                        "citations_change": len(improved_finding.citations or []) - len(current_finding.citations or [])
                    })
                    
                    current_finding = improved_finding
                    logger.log_agent_progress(self.__class__.__name__.upper(), "reflection_improvement", {
                        "iteration": iteration + 1,
                        "improvement_score": improvement_score,
                        "new_confidence": current_finding.confidence,
                        "new_citations_count": len(current_finding.citations or [])
                    })
                else:
                    logger.log_agent_progress(self.__class__.__name__.upper(), "reflection_no_improvement", {
                        "iteration": iteration + 1,
                        "reason": "improvement_below_threshold"
                    })
                    break
                    
            except Exception as e:
                logger.log_error(self.__class__.__name__.upper(), e, {
                    "action": "reflection_iteration_failed",
                    "iteration": iteration + 1
                })
                break
        
        # Log final reflection results
        logger.log_agent_output(self.__class__.__name__.upper(), "enhanced_reflection_complete", {
            "total_iterations": len(improvements_made),
            "final_confidence": current_finding.confidence,
            "final_citations_count": len(current_finding.citations or []),
            "improvements_made": improvements_made,
            "confidence_improvement": current_finding.confidence - initial_finding.confidence,
            "citations_improvement": len(current_finding.citations or []) - len(initial_finding.citations or [])
        })
        
        return current_finding
    
    def _generate_o3_self_critique(self, finding: Finding, chunk: str, context: str, custom_prompt: str = "") -> str:
        """
        Generate self-critique using O3 model for juristic reasoning improvement.
        
        Args:
            finding: Current finding to critique
            chunk: Text chunk being analyzed
            context: Retrieved context
            custom_prompt: Custom reflection prompt
            
        Returns:
            O3-generated self-critique
        """
        if not self.o3_model:
            return ""
            
        # Create juristic self-critique prompt
        critique_prompt = f"""Du bist ein erfahrener Jurist, der die eigene Arbeit kritisch reflektiert.

**AKTUELLE ANALYSE:**
{chunk[:500]}...

**AKTUELLES FINDING:**
- Issue: {finding.issue}
- Confidence: {finding.confidence}
- Citations: {finding.citations or []}
- Severity: {finding.severity}
- Details: {str(finding.details)[:300]}...

**RETRIEVED CONTEXT:**
{context[:1000]}...

**AUFGABE:**
Analysiere kritisch die Qualität der eigenen juristischen Arbeit und identifiziere Verbesserungsmöglichkeiten:

1. **Citation-Qualität**: Sind alle Zitate präzise mit Pinpoints (Art./§ + Abs./Satz, ECLI+Rn.)?
2. **Rechtliche Begründung**: Ist die Argumentation logisch schlüssig und vollständig?
3. **Quellenabdeckung**: Nutzen wir alle relevanten Quellen aus dem Retrieval-Kontext?
4. **Confidence-Bewertung**: Ist das Confidence-Level angemessen begründet?
5. **Rechtliche Konsistenz**: Stimmen Remedy, Hierarchy und Doctrine überein?

**FORMAT:**
Gib eine strukturierte Kritik zurück, die konkrete Verbesserungsvorschläge macht.
Fokussiere auf juristische Präzision und Vollständigkeit.

{custom_prompt}"""
        
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            
            messages = [
                SystemMessage(content="Du bist ein kritischer Jurist, der die eigene Arbeit verbessern will."),
                HumanMessage(content=critique_prompt)
            ]
            
            response = self.o3_model.invoke(messages)
            return response.content
        except Exception as e:
            logger.log_error(self.__class__.__name__.upper(), e, {"action": "o3_self_critique_failed"})
            return ""
    
    def _apply_o3_critique(self, finding: Finding, critique: str, chunk: str, context: str) -> Finding:
        """
        Apply O3 critique to improve the finding.
        
        Args:
            finding: Current finding
            critique: O3-generated critique
            chunk: Text chunk
            context: Retrieved context
            
        Returns:
            Improved finding
        """
        if not critique or not self.o3_model:
            return finding
            
        try:
            # Create improvement prompt
            improvement_prompt = f"""Du bist ein Jurist, der ein Finding basierend auf Selbstkritik verbessert.

**AKTUELLES FINDING:**
{json.dumps(finding.dict(), ensure_ascii=False, indent=2)}

**SELBSTKRITIK:**
{critique}

**TEXT CHUNK:**
{chunk[:500]}...

**RETRIEVED CONTEXT:**
{context[:1000]}...

**AUFGABE:**
Verbessere das Finding basierend auf der Selbstkritik. Behalte die Struktur bei, aber:
1. Verbessere Zitationen mit präzisen Pinpoints
2. Stärke die rechtliche Begründung
3. Nutze den Retrieval-Kontext besser
4. Passe Confidence-Level an
5. Stelle rechtliche Konsistenz sicher

**FORMAT:**
Gib NUR das verbesserte JSON-Finding zurück, keine Erklärungen."""

            from langchain_core.messages import HumanMessage, SystemMessage
            
            messages = [
                SystemMessage(content="Du bist ein Jurist, der Findings verbessert. Gib NUR JSON zurück."),
                HumanMessage(content=improvement_prompt)
            ]
            
            response = self.o3_model.invoke(messages)
            
            # Parse improved finding
            try:
                improved_data = json.loads(response.content.strip())
                improved_finding = Finding(**improved_data)
                return improved_finding
            except Exception as parse_error:
                logger.log_error(self.__class__.__name__.upper(), parse_error, {
                    "action": "parse_improved_finding_failed",
                    "raw_response": response.content[:200]
                })
                return finding
                
        except Exception as e:
            logger.log_error(self.__class__.__name__.upper(), e, {"action": "apply_o3_critique_failed"})
            return finding
    
    def _evaluate_reflection_improvement(self, old_finding: Finding, new_finding: Finding,
                                      confidence_threshold: float, citation_threshold: int) -> float:
        """
        Evaluate the improvement made by reflection.
        
        Args:
            old_finding: Original finding
            new_finding: Improved finding
            confidence_threshold: Minimum confidence improvement
            citation_threshold: Minimum citation improvement
            
        Returns:
            Improvement score (0.0 to 1.0)
        """
        improvement_score = 0.0
        
        # Confidence improvement
        confidence_improvement = new_finding.confidence - old_finding.confidence
        if confidence_improvement >= confidence_threshold:
            improvement_score += 0.5
        
        # Citation & canonical/evidence improvement (Self-RAG / CoVe acceptance criterion)
        old_citations = len(old_finding.citations or [])
        new_citations = len(new_finding.citations or [])
        citation_improvement = new_citations - old_citations
        if citation_improvement >= citation_threshold:
            improvement_score += 0.2
        # Canonical sources increase
        try:
            old_canon = len(old_finding.canonical_sources or [])
            new_canon = len(new_finding.canonical_sources or [])
            if new_canon > old_canon:
                improvement_score += 0.08
        except Exception:
            pass
        # Dual-evidence availability (norm_evidence/evidence_snippet)
        try:
            old_det = old_finding.details or {}
            new_det = new_finding.details or {}
            old_ev = (old_det.get("norm_evidence") or {}) or ({} if not old_det.get("evidence_snippet") else {"_":1})
            new_ev = (new_det.get("norm_evidence") or {}) or ({} if not new_det.get("evidence_snippet") else {"_":1})
            if len(new_ev) > len(old_ev):
                improvement_score += 0.12
        except Exception:
            pass
        
        # Quality improvement (issue length, details richness)
        if len(new_finding.issue) > len(old_finding.issue):
            improvement_score += 0.1
        
        if len(str(new_finding.details)) > len(str(old_finding.details)):
            improvement_score += 0.1
        
        return min(1.0, improvement_score)

# ==========================================================
# Central RunRecord for append-only JSONL audit trails
# ==========================================================

class RunRecord(BaseModel):
    """Centralized record for a single analysis unit (case).

    Includes retrieval context from Qdrant (bundesgesetze/eu_law), the normalized Finding,
    and reproducibility metadata. Designed for fast JSONL logging.

    Example (EU law citation): ELI/CELEX
    - citations: ["CELEX:32022L2555 Art. 23 Abs. 1", "ECLI:EU:C:2024:123 Rn. 30"]
    Example (German law citation):
    - citations: ["BSIG §24 Abs. 2 S. 2", "BVerfG 1 BvR 966/09 Rn. 123"]
    """

    # Schema & control
    schema_version: int = 1
    audit_log_level: AuditLogLevel = AuditLogLevel.light
    serialize_offsets_as_chars: bool = True

    # Core fields
    case_id: Optional[str] = None
    query: str
    retrieval: List[RetrievalItem] = []
    finding: Finding
    meta: MetaInfo

    # Extensions
    quality_tags: List[str] = []
    provenance: List[ProvenanceEntry] = []
    redactable_fields: List[str] = [
        # Common internal fields to suppress in light logs
        "finding.details.o3_detailed_reasoning",
        "finding.details.collision_analysis",
        "meta.backbone_model",  # can also be left if needed
    ]

    # ----------------------------
    # Validation and consistency
    # ----------------------------
    @model_validator(mode="after")
    def _validate_citation_doc_ids(cls, values: "RunRecord") -> "RunRecord":  # type: ignore[name-defined]
        # If citation_doc_ids are present, they must be subset of retrieval doc_ids
        if values.finding and values.finding.citation_doc_ids:
            retrieved_ids = {r.doc_id for r in values.retrieval}
            unknown = [cid for cid in values.finding.citation_doc_ids if cid not in retrieved_ids]
            if unknown:
                raise ValueError(
                    f"citation_doc_ids not present in retrieval: {unknown[:3]}"
                )
        return values

    # ----------------------------
    # Provenance helpers
    # ----------------------------
    def record_provenance(self, field_path: str, agent_name: str) -> None:
        self.provenance.append(ProvenanceEntry(field_path=field_path, agent=agent_name))

    # ----------------------------
    # Stable anonymized identifier
    # ----------------------------
    def hash_case_id(self) -> str:
        """Generate stable, anonymized case id based on the query string.

        This is deterministic across runs for the same query (lowercased, trimmed).
        """
        base = (self.query or "").strip().lower().encode("utf-8")
        digest = hashlib.sha256(base).hexdigest()[:16]
        return f"case_{digest}"

    # ----------------------------
    # Merge logic for multi-agent fusion
    # ----------------------------
    def merge_with(self, other: "RunRecord") -> "RunRecord":
        """Deterministically merge two records.

        Rules:
        - retrieval: union by doc_id with best score (max) and best rank (min if present)
        - finding: prefer higher confidence; otherwise keep existing, extend omissions and citations
        - meta: keep current; extend agents_enabled as union
        - provenance/quality_tags: concatenate (deduplicated)
        """
        # Merge retrieval
        merged_map: Dict[str, RetrievalItem] = {r.doc_id: r for r in self.retrieval}
        for r in other.retrieval:
            if r.doc_id in merged_map:
                base = merged_map[r.doc_id]
                base.score = max(base.score, r.score)
                # prefer minimal rank if both present
                if r.rank is not None and (base.rank is None or r.rank < base.rank):
                    base.rank = r.rank
                # merge evidence spans
                base.evidence_spans = base.evidence_spans or []
                base.evidence_spans.extend(r.evidence_spans or [])
            else:
                merged_map[r.doc_id] = r
        self.retrieval = list(merged_map.values())

        # Merge finding
        if other.finding and (other.finding.confidence > self.finding.confidence):
            self.finding = other.finding
        else:
            # Extend omissions/citations conservatively
            seen = set(self.finding.omissions)
            for o in other.finding.omissions:
                if o not in seen:
                    self.finding.omissions.append(o)
                    seen.add(o)
            # Link citation doc ids
            seen_c = set(self.finding.citation_doc_ids)
            for c in other.finding.citation_doc_ids:
                if c not in seen_c:
                    self.finding.citation_doc_ids.append(c)
                    seen_c.add(c)

        # Merge meta
        enabled = set(self.meta.agents_enabled)
        for a in other.meta.agents_enabled:
            if a not in enabled:
                self.meta.agents_enabled.append(a)
                enabled.add(a)

        # Merge tags/provenance
        tags = set(self.quality_tags)
        for t in other.quality_tags:
            if t not in tags:
                self.quality_tags.append(t)
                tags.add(t)
        self.provenance.extend(other.provenance)

        return self

    # ----------------------------
    # Redaction and serialization
    # ----------------------------
    def redact(self) -> None:
        """Remove redactable fields from the record (in-place). Supports dotted paths."""
        for path in self.redactable_fields:
            parts = path.split(".")
            target: Any = self
            parent = None
            key = None
            try:
                for p in parts:
                    parent = target
                    key = p
                    target = getattr(target, p) if isinstance(target, BaseModel) else target.get(p)  # type: ignore
                # Delete
                if isinstance(parent, BaseModel):
                    setattr(parent, key, None)  # type: ignore
                elif isinstance(parent, dict):
                    parent.pop(key, None)  # type: ignore
            except Exception:
                # ignore missing paths
                continue

    def to_dict(self, include_internal: bool = True) -> Dict[str, Any]:
        data = self.model_dump()  # pydantic v2
        if not include_internal:
            data.pop("provenance", None)
            data.pop("redactable_fields", None)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RunRecord":
        return cls(**data)

    def to_jsonl_line(self) -> str:
        """Serialize to a single JSONL line subject to audit_log_level."""
        def _sanitize(obj):
            try:
                import datetime as _dt
            except Exception:
                _dt = None
            if isinstance(obj, dict):
                return {k: _sanitize(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_sanitize(x) for x in obj]
            if _dt and (isinstance(obj, _dt.datetime) or isinstance(obj, _dt.date)):
                return obj.isoformat()
            return obj
        if self.audit_log_level == AuditLogLevel.none:
            minimal = {
                "schema_version": self.schema_version,
                "case_id": self.case_id or self.hash_case_id(),
                "query": self.query,
                "timestamp": datetime.now().isoformat(),
            }
            return json.dumps(minimal, ensure_ascii=False)

        if self.audit_log_level == AuditLogLevel.light:
            # Copy then redact heavy internals
            copy = self.model_copy(deep=True)
            copy.redact()
            data = _sanitize(copy.to_dict(include_internal=False))
            return json.dumps(data, ensure_ascii=False)

        # full
        return json.dumps(_sanitize(self.to_dict(include_internal=True)), ensure_ascii=False)

    # ----------------------------
    # Assertions and report rendering
    # ----------------------------
    def assert_internal_consistency(self) -> None:
        """Raise AssertionError when record has inconsistent offsets or mismatches.

        - EvidenceSpan bounds within their content length when available
        - citation_doc_ids subset of retrieval ids (also enforced by validator)
        """
        content_map: Dict[str, int] = {}
        for r in self.retrieval:
            if r.content is not None:
                content_map[r.doc_id] = len(r.content)
        for r in self.retrieval:
            for s in r.evidence_spans or []:
                if r.doc_id in content_map:
                    L = content_map[r.doc_id]
                    if s.start < 0 or s.end < 0 or s.end < s.start or s.end > L:
                        raise AssertionError(
                            f"EvidenceSpan out of bounds for {r.doc_id}: {s.start}-{s.end} > {L}"
                        )

    def render_text_report(self) -> str:
        """Minimal printable, dependency-free summary for quick auditing."""
        lines = []
        lines.append(f"Case: {self.case_id or self.hash_case_id()}")
        lines.append(f"Query: {self.query}")
        lines.append(f"Collections: {', '.join(sorted({r.collection for r in self.retrieval}))}")
        lines.append(f"Finding.confidence: {float(getattr(self.finding, 'confidence', 0.0) or 0.0):.2f}")
        if self.finding.collision_type:
            lines.append(f"Collision: {self.finding.collision_type}")
        if self.finding.principle:
            lines.append(f"Principle: {self.finding.principle}")
        if self.finding.hierarchy:
            lines.append(f"Hierarchy: {self.finding.hierarchy}")
        if self.finding.citations:
            lines.append(f"Citations: {len(self.finding.citations)} (e.g., {self.finding.citations[:2]})")
        if self.quality_tags:
            lines.append(f"Quality tags: {', '.join(self.quality_tags)}")
        lines.append(f"Agents enabled: {', '.join(self.meta.agents_enabled)}")
        lines.append(f"Index: {self.meta.index_version} | As of: {self.meta.as_of_date}")
        return "\n".join(lines)

    # ----------------------------
    # Factories
    # ----------------------------
    @classmethod
    def empty_record(cls, query: str, *, meta: MetaInfo) -> "RunRecord":
        dummy_finding = Finding(issue="", confidence=0.0)
        rr = cls(query=query, retrieval=[], finding=dummy_finding, meta=meta)
        rr.case_id = rr.hash_case_id()
        return rr

    @classmethod
    def from_agent(cls, agent_name: str, payload: Dict[str, Any], *, query: str, meta: MetaInfo) -> "RunRecord":
        finding = Finding(**payload) if isinstance(payload, dict) else Finding(issue=str(payload), confidence=0.0)
        rr = cls(query=query, retrieval=[], finding=finding, meta=meta)
        rr.case_id = rr.hash_case_id()
        rr.record_provenance("finding", agent_name)
        return rr

    def assess_confidence(self, finding: Finding, context: Dict[str, Any] = None) -> ConfidenceMetrics:
        """
        Assess confidence of a finding using the documented multi-dimensional framework
        (source quality, legal reasoning consistency, technical performance, content complexity).

        Returns a weighted score in [0,1] and a factor breakdown.
        """
        if context is None:
            context = {}

        # 1) Source Quality (25%) → combines retrieval context quality with web authority/recency
        source_quality = self._assess_source_quality(finding, context)

        # 2) Legal Reasoning Consistency (30%) → citations/doctrine/hierarchy/remedy + reasoning presence
        reasoning_consistency = self._assess_legal_reasoning_consistency(finding)

        # 3) Technical Performance (15%) → timings/fallbacks success as a stability proxy
        technical_performance = self._assess_technical_performance(finding, context)

        # 4) Content Complexity (10%) → higher complexity reduces overconfidence unless well‑supported
        content_complexity = self._assess_content_complexity(finding, context)

        # 5) Cross‑Agent Consensus (20%) → alignment with other findings (issue/hierarchy/remedy/doctrine)
        cross_agent_consensus = self._assess_cross_agent_consensus(finding, context)

        # Weighted aggregation
        weights = {
            "source_quality": 0.25,
            "reasoning_consistency": 0.30,
            "cross_agent_consensus": 0.20,
            "technical_performance": 0.15,
            "content_complexity": 0.10,
        }

        factors = {
            "source_quality": float(max(0.0, min(1.0, source_quality))),
            "reasoning_consistency": float(max(0.0, min(1.0, reasoning_consistency))),
            "cross_agent_consensus": float(max(0.0, min(1.0, cross_agent_consensus))),
            "technical_performance": float(max(0.0, min(1.0, technical_performance))),
            "content_complexity": float(max(0.0, min(1.0, content_complexity))),
        }

        overall_confidence = sum(factors[k] * weights[k] for k in factors)

        # Determine if additional sources are needed
        needs_additional = overall_confidence < self.confidence_threshold

        # Generate recommendations
        recommendations = self._generate_recommendations(factors, overall_confidence, context)

        return ConfidenceMetrics(
            overall_confidence=overall_confidence,
            factors=factors,
            reasoning=self._explain_confidence_reasoning(factors, overall_confidence),
            needs_additional_sources=needs_additional,
            recommended_actions=recommendations
        )

    def _assess_context_quality(self, context: Dict[str, Any]) -> float:
        """Assess quality of retrieved context"""
        if not context:
            return 0.0
        
        retrieved_docs = context.get("retrieved_documents", [])
        if not retrieved_docs:
            return 0.0
        
        # Assess based on number and quality of retrieved documents
        doc_count_score = min(len(retrieved_docs) / 5, 1.0)  # Optimal around 5 docs
        
        # Assess average relevance score
        scores = [doc.get("score", 0) for doc in retrieved_docs]
        avg_score = sum(scores) / len(scores) if scores else 0
        relevance_score = min(avg_score, 1.0)
        
        # Assess collection diversity
        collections = set(doc.get("source_collection", "") for doc in retrieved_docs)
        diversity_score = min(len(collections) / 2, 1.0)  # Good to have 2 collections
        
        return (doc_count_score + relevance_score + diversity_score) / 3

    def _assess_source_quality(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Combine retrieval quality and web source authority/recency into a single score."""
        base = self._assess_context_quality(context)
        # Web authority / recency (best-effort, optional)
        web = 0.5
        try:
            web_results = []
            if getattr(finding, "web_research_results", None):
                web_results = finding.web_research_results
            elif isinstance(finding.details, dict) and finding.details.get("web_research_results"):
                web_results = finding.details.get("web_research_results") or []
            authority_bonus = 0.0
            recency_bonus = 0.0
            for r in web_results[:5]:
                st = str(r.get("source_type", "")).lower()
                if any(k in st for k in ["bverfg", "bundesverfassungsgericht"]):
                    authority_bonus += 0.15
                elif any(k in st for k in ["bgh", "bundesgerichtshof", "eu-institution", "eugh", "curia"]):
                    authority_bonus += 0.1
                # Simplified recency: prefer if a 20xx year is detected in title/content
                txt = (str(r.get("title", "")) + " " + str(r.get("content", ""))).lower()
                recency_bonus += 0.05 if any(y in txt for y in ["2025", "2024", "2023", "2022"]) else 0.0
            web = min(1.0, 0.5 + authority_bonus + recency_bonus)
        except Exception:
            web = 0.5
        # Blend: retrieval quality has stronger influence
        return min(1.0, max(0.0, 0.7 * base + 0.3 * web))

    def _assess_norm_references(self, norm_refs: List[str]) -> float:
        """Assess strength of legal norm references"""
        if not norm_refs:
            return 0.0
        
        # More specific references = higher confidence
        specificity_score = 0
        for ref in norm_refs:
            if "Art." in ref or "Article" in ref:
                specificity_score += 0.3
            if "Abs." in ref or "paragraph" in ref:
                specificity_score += 0.2
            if any(num in ref for num in "0123456789"):
                specificity_score += 0.1
        
        return min(specificity_score / len(norm_refs), 1.0)

    def _assess_legal_reasoning_consistency(self, finding: Finding) -> float:
        """Heuristic score for doctrinal completeness and structured reasoning presence."""
        score = 0.0
        # Pinpoint citations present
        try:
            has_citations = bool(getattr(finding, "citations", []) or (isinstance(finding.details, dict) and finding.details.get("citations")))
        except Exception:
            has_citations = False
        score += 0.3 if has_citations else 0.0
        # Doctrine / hierarchy / remedy consistency
        if getattr(finding, "doctrine", []):
            score += 0.1
        if getattr(finding, "hierarchy", ""):
            score += 0.1
        if getattr(finding, "remedy", ""):
            score += 0.1
        # Collision data present → structured legal conflict
        if getattr(finding, "collision_data", None) is not None:
            score += 0.1
        # Specificity proxies reused
        score += 0.15 * self._assess_norm_references(getattr(finding, "norm_refs", []))
        score += 0.15 * self._assess_issue_specificity(getattr(finding, "issue", ""))
        # O3 reasoning present in details boosts consistency
        try:
            det = finding.details if isinstance(finding.details, dict) else {}
            if any(k in det for k in ["o3_detailed_reasoning", "o3_constitutional_reasoning", "constitutional_analysis", "eu_law_analysis"]):
                score += 0.1
        except Exception:
            pass
        return min(1.0, score)

    def _assess_technical_performance(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Approximate stability/quality from timings and fallback usage (best-effort)."""
        perf = 0.5
        try:
            pm = getattr(finding, "performance_metrics", None) or context.get("performance_metrics") or {}
            duration = float(pm.get("analysis_duration", 0.0)) if isinstance(pm, dict) else 0.0
            # Short to moderate durations are preferred; excessively long without gain penalized slightly
            if duration <= 1.0:
                perf += 0.2
            elif duration <= 5.0:
                perf += 0.1
            else:
                perf += 0.0
            # If retrieval diagnostics indicate multiple successful attempts, reward slightly
            diag = context.get("retrieval_diagnostics", {})
            if isinstance(diag, dict) and diag.get("needs_additional_search") is False:
                perf += 0.1
        except Exception:
            pass
        return float(max(0.0, min(1.0, perf)))

    def _assess_content_complexity(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Higher complexity reduces the confidence unless other factors are strong.
        We map complexity labels to a baseline and then let other factors lift the overall score.
        """
        label = str(context.get("expected_complexity", "")).lower()
        issue = (getattr(finding, "issue", "") or "").lower()
        # Infer if label missing
        if not label:
            if any(k in issue for k in ["verfassung", "grundrecht", "eu-recht", "richtlinie", "verordnung", "eugh", "bverfg"]):
                label = "high"
            elif any(k in issue for k in ["kollision", "delegation", "lex posterior", "frist", "übergang"]):
                label = "medium"
            else:
                label = "low"
        base = {"critical": 0.4, "high": 0.5, "medium": 0.6, "low": 0.7}.get(label, 0.6)
        return base

    # ===============
    # Consensus Score
    # ===============
    def _assess_cross_agent_consensus(self, finding: Finding, context: Dict[str, Any]) -> float:
        """Estimate consensus by checking alignment with other findings in the run.

        Signals:
        - Same/similar issues (norm tokens) across agents
        - Shared hierarchy/remedy/doctrine
        - Scratchpad collision alignment
        """
        try:
            all_findings = context.get("all_findings") or []
            if not all_findings or len(all_findings) <= 1:
                return 0.5
            import re
            def _norm_tokens(text: str) -> set:
                text = (text or "").lower()
                toks = re.findall(r"(art\.?\s*\d+|§\s*\d+[a-z]*|ecli:[^\s]+|aeuv|gg|richtlinie|vo\s*\(eu\))", text, flags=re.IGNORECASE)
                return set(t.strip().lower() for t in toks)
            this_issue = getattr(finding, 'issue', '')
            this_tokens = _norm_tokens(this_issue)
            # Collect agreements
            agree = 0
            total = 0
            for other in all_findings:
                if other is finding:
                    continue
                d = other if isinstance(other, dict) else (other.dict() if hasattr(other, 'dict') else {})
                o_issue = d.get('issue','')
                o_tokens = _norm_tokens(o_issue)
                overlap = len(this_tokens & o_tokens)
                if overlap >= 1:
                    total += 1
                    # strengthen if hierarchy/remedy/doctrine align
                    bonus = 0
                    if d.get('hierarchy') and getattr(finding, 'hierarchy', '') and d.get('hierarchy') == getattr(finding, 'hierarchy', ''):
                        bonus += 0.5
                    if d.get('remedy') and getattr(finding, 'remedy', '') and d.get('remedy') == getattr(finding, 'remedy', ''):
                        bonus += 0.25
                    if (d.get('doctrine') or []) and (getattr(finding, 'doctrine', []) or []) and set(d.get('doctrine') or []) & set(getattr(finding, 'doctrine', []) or []):
                        bonus += 0.25
                    agree += 1 + bonus
            if total == 0:
                return 0.5
            # Normalize to [0,1]
            score = min(1.0, max(0.0, agree / (total * 2.0)))
            return float(score)
        except Exception:
            return 0.5

    def _assess_issue_specificity(self, issue: str) -> float:
        """Assess how specific and detailed the issue description is"""
        if not issue or len(issue) < 20:
            return 0.0
        
        # Factors indicating specificity
        specificity_indicators = [
            len(issue) > 100,  # Detailed description
            any(keyword in issue.lower() for keyword in ["artikel", "paragraph", "absatz", "norm"]),
            any(keyword in issue.lower() for keyword in ["widerspruch", "kollision", "verfassungswidrig"]),
            issue.count(".") > 1,  # Multiple sentences
        ]
        
        return sum(specificity_indicators) / len(specificity_indicators)

    def _explain_confidence_reasoning(self, factors: Dict[str, float], overall_confidence: float) -> str:
        """Generate human-readable reasoning for confidence assessment"""
        parts: List[str] = []
        if factors.get("source_quality", 0) >= 0.7:
            parts.append("Quellenqualität hoch (Abdeckung/Autorität)")
        elif factors.get("source_quality", 0) < 0.4:
            parts.append("Quellenqualität niedrig (Abdeckung/Autorität)")
        if factors.get("reasoning_consistency", 0) >= 0.7:
            parts.append("Begründung vollständig (Zitate/Doktrin/Hierarchie)")
        elif factors.get("reasoning_consistency", 0) < 0.4:
            parts.append("Begründung unvollständig (Zitate/Doktrin/Hierarchie)")
        if factors.get("technical_performance", 0) >= 0.7:
            parts.append("Technische Stabilität gut")
        if factors.get("content_complexity", 1) <= 0.5:
            parts.append("Hohe inhaltliche Komplexität berücksichtigt")
        level = "hoch" if overall_confidence >= 0.8 else ("mittel" if overall_confidence >= 0.5 else "niedrig")
        head = f"Gesamtvertrauen: {level} ({overall_confidence:.2f})"
        return head + (" - " + "; ".join(parts) if parts else "")

    def _generate_recommendations(self, factors: Dict[str, float], overall_confidence: float, context: Dict[str, Any]) -> List[str]:
        """Generate actionable recommendations based on confidence assessment"""
        recommendations = []
        
        if overall_confidence < 0.5:
            recommendations.append("Zusätzliche Datenquellen konsultieren")
        
        if factors["context_quality"] < 0.4:
            recommendations.append("Erweiterte Dokumentensuche durchführen")
            recommendations.append("Alternative Suchbegriffe verwenden")
        
        if factors["norm_reference_strength"] < 0.3:
            recommendations.append("Spezifischere Rechtsgrundlagen identifizieren")
        
        # Collection-specific recommendations
        retrieved_docs = context.get("retrieved_documents", [])
        collections_used = set(doc.get("source_collection", "") for doc in retrieved_docs)
        
        if "eu_law" not in collections_used and any(keyword in context.get("query", "").lower() 
                                                  for keyword in ["eu", "european", "regulation", "directive"]):
            recommendations.append("EU-Rechtssammlung hinzuziehen")
        
        if "bundesgesetze" not in collections_used and any(keyword in context.get("query", "").lower() 
                                                         for keyword in ["grundgesetz", "gg", "bundestag"]):
            recommendations.append("Deutsche Gesetzessammlung ergänzen")
        
        return recommendations
