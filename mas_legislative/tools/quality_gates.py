from typing import List, Dict, Any, Optional
from mas_legislative.agents.base import Finding
from .citation_resolver import resolve_and_normalize_citations
from .norm_normalizer import normalize_citations_list, normalize_norm_refs, looks_like_counter_norm


REQUIRED_HIERARCHY_KEYS = {
    "gg": "gg_supremacy",
    "grundgesetz": "gg_supremacy",
    "eu": "eu_primacy",
    "richtlinie": "eu_primacy",
    "verordnung": "eu_primacy",
    "aeuv": "eu_primacy",
    "tfeu": "eu_primacy",
}


def evidence_tagger(finding: Finding) -> Finding:
    """
    Ensure at least one pinpoint citation exists before the finding can be emitted.
    Populates finding.citations (normalized). Non-destructive to original fields.
    """
    candidate_texts: List[str] = [finding.issue]
    # scan details strings
    for k, v in (finding.details or {}).items():
        if isinstance(v, str):
            candidate_texts.append(v)
    # scan web research snippets
    for wr in getattr(finding, "web_research_results", []) or []:
        if isinstance(wr, dict):
            candidate_texts.append(wr.get("title", ""))
            candidate_texts.append(wr.get("content", ""))
    citations = resolve_and_normalize_citations(candidate_texts)
    # Normalize citations (synonyms + §§ splitting)
    finding.citations = normalize_citations_list(citations)
    # Mirror citations into details["citations"] for downstream consumers (e.g., LCGS mapper)
    if finding.details is None:
        finding.details = {}
    try:
        finding.details["citations"] = citations
    except Exception:
        # Ensure details acts like a dict even if mutated elsewhere
        finding.details = dict(finding.details or {})
        finding.details["citations"] = citations
    return finding


def hierarchy_tagger(finding: Finding) -> Finding:
    """
    Assign hierarchy based on issue/details keywords if not already set by agents.
    """
    if getattr(finding, "hierarchy", None):
        return finding
    haystack = (finding.issue + "\n" + str(finding.details)).lower()
    for key, label in REQUIRED_HIERARCHY_KEYS.items():
        if key in haystack:
            finding.hierarchy = label
            return finding
    # leave empty; other agents (temporal/structure/collision) may fill later
    return finding


def validate_phase1_gates(findings: List[Finding], options: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """
    Run Phase-1 gates and split into valid vs. blocked.
    A finding is valid if it has at least one citation after evidence_tagger.
    """
    options = options or {}
    disable_evidence = bool(options.get("disable_evidence_gate", False))
    disable_hierarchy = bool(options.get("disable_hierarchy_gate", False))
    processed: List[Finding] = []
    blocked: List[Dict[str, Any]] = []
    for f in findings:
        if not disable_evidence:
            f = evidence_tagger(f)
        if not disable_hierarchy:
            f = hierarchy_tagger(f)
        # ScopeGate (Phase 2): relabel out-of-scope theses as Policy Note unless a counter-norm is present
        normalized_refs = normalize_norm_refs(getattr(f, "norm_refs", []))
        has_counter_norm = looks_like_counter_norm(f.citations, normalized_refs)

        # If evidence gate is disabled, do not block on missing citations
        if disable_evidence or f.citations:
            # Relabel if no concrete counter-norm
            if not has_counter_norm:
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details["policy_note"] = True
                f.details["scope_note"] = "Relabeled to Policy Note due to missing concrete counter-norm"
            processed.append(f)
        else:
            blocked.append({
                "issue": f.issue,
                "reason": "missing_citation",
                "severity": f.severity,
            })
    return {"validated": processed, "blocked": blocked}


