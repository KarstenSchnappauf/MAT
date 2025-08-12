from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List, Tuple, Union
from pydantic import BaseModel, Field, model_validator
from enum import Enum
import json
from datetime import datetime
import threading
import hashlib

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
    evidence_spans: List[EvidenceSpan] = []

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
    # 🆕 Normalized fields (non-breaking, optional) for stricter downstream processing
    collision_type: Optional[CollisionType] = None
    principle: Optional[LegalPrinciple] = None
    omissions: List[str] = []
    explanation: Optional[str] = None
    # Link citations to retrieval evidence via doc ids for validation
    citation_doc_ids: List[str] = []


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
    
    def __init__(self):
        self.scratchpad_lock = threading.Lock()
        self.agent_name = self.__class__.__name__
        self.performance_tracker = {}

    @abstractmethod
    def run(self, *args, **kwargs) -> Any:
        ...
    
    def update_scratchpad(self, scratchpad: AgentScratchpad, insights: List[str], 
                         collision_data: Optional[CollisionData] = None) -> None:
        """Update shared scratchpad with agent insights"""
        with self.scratchpad_lock:
            scratchpad.agent_insights[self.agent_name] = insights
            if collision_data:
                scratchpad.collision_findings.append(collision_data)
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
            
            # Build full citation
            full_citation = f"{law_name}"
            if paragraph != "Unbekannt":
                full_citation += f", {paragraph}"
            if metadata.get("absatz"):
                full_citation += f" Abs. {metadata.get('absatz')}"
            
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
            data = copy.to_dict(include_internal=False)
            return json.dumps(data, ensure_ascii=False)

        # full
        return json.dumps(self.to_dict(include_internal=True), ensure_ascii=False)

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
        lines.append(f"Finding.confidence: {self.finding.confidence:.2f}")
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
        Assess confidence in a finding based on various factors
        
        Args:
            finding: The finding to assess
            context: Additional context (retrieved documents, etc.)
            
        Returns:
            ConfidenceMetrics with detailed confidence assessment
        """
        if context is None:
            context = {}
        
        # Base confidence factors
        factors = {
            "finding_confidence": finding.confidence,
            "context_quality": self._assess_context_quality(context),
            "norm_reference_strength": self._assess_norm_references(finding.norm_refs),
            "issue_specificity": self._assess_issue_specificity(finding.issue)
        }
        
        # Calculate weighted overall confidence
        weights = {
            "finding_confidence": 0.4,
            "context_quality": 0.3,
            "norm_reference_strength": 0.2,
            "issue_specificity": 0.1
        }
        
        overall_confidence = sum(factors[f] * weights[f] for f in factors)
        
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
        reasoning_parts = []
        
        if factors["finding_confidence"] > 0.8:
            reasoning_parts.append("Agent zeigt hohe Sicherheit in der Analyse")
        elif factors["finding_confidence"] < 0.5:
            reasoning_parts.append("Agent zeigt Unsicherheit in der Analyse")
        
        if factors["context_quality"] > 0.7:
            reasoning_parts.append("Gute Qualität der abgerufenen Rechtsdokumente")
        elif factors["context_quality"] < 0.4:
            reasoning_parts.append("Schwache Kontextqualität aus Dokumentenabfrage")
        
        if factors["norm_reference_strength"] > 0.6:
            reasoning_parts.append("Starke Bezugnahme auf spezifische Rechtsnormen")
        elif factors["norm_reference_strength"] < 0.3:
            reasoning_parts.append("Schwache oder unspezifische Normverweise")
        
        confidence_level = "hoch" if overall_confidence > 0.8 else "mittel" if overall_confidence > 0.5 else "niedrig"
        
        base_reasoning = f"Gesamtvertrauen: {confidence_level} ({overall_confidence:.2f})"
        if reasoning_parts:
            return base_reasoning + " - " + "; ".join(reasoning_parts)
        return base_reasoning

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
