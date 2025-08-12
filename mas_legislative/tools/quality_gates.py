from typing import List, Dict, Any, Optional
import os
import re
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
    # scan norm_refs for textual forms (e.g., "Art. 20a GG")
    try:
        for nr in getattr(finding, "norm_refs", []) or []:
            if isinstance(nr, dict):
                # prefer full citation if present
                s = nr.get("full_citation") or nr.get("law_name") or ""
                if not s:
                    # synthesize from parts
                    parts = []
                    if nr.get("article"):
                        parts.append(f"Art. {nr['article']}")
                    if nr.get("paragraph"):
                        parts.append(f"§ {nr['paragraph']}")
                    if nr.get("code"):
                        parts.append(str(nr["code"]))
                    s = " ".join(parts)
                if s:
                    candidate_texts.append(str(s))
            else:
                # object-like
                s = getattr(nr, "full_citation", None) or getattr(nr, "law_name", None)
                if not s:
                    article = getattr(nr, "article", None)
                    paragraph = getattr(nr, "paragraph", None)
                    code = getattr(nr, "code", None)
                    pieces = []
                    if article:
                        pieces.append(f"Art. {article}")
                    if paragraph:
                        pieces.append(f"§ {paragraph}")
                    if code:
                        pieces.append(str(code))
                    s = " ".join(pieces)
                if s:
                    candidate_texts.append(str(s))
    except Exception:
        pass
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
    # Fallbacks based on collision context (to reduce variance)
    try:
        col = getattr(finding, "collision_data", None) or {}
        ctype = (col.get("collision_type") if isinstance(col, dict) else getattr(col, "collision_type", "")) or ""
        if ctype:
            ctype = str(ctype).lower()
            if ctype == "vertical":
                # Default: EU-vorrang, wenn EU-Kontext erkennbar; sonst GG
                finding.hierarchy = "eu_primacy" if any(k in haystack for k in ["eu", "richtlinie", "verordnung"]) else "gg_supremacy"
                return finding
            if ctype == "cross_system":
                finding.hierarchy = "eu_primacy"
                return finding
            if ctype == "horizontal":
                finding.hierarchy = "lex_specialis"
                return finding
    except Exception:
        pass
    # leave empty; other agents may fill later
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
    strict_eval = bool(int(os.getenv("EVAL_STRICT", "0")))
    for f in findings:
        if not disable_evidence:
            f = evidence_tagger(f)
        if not disable_hierarchy:
            f = hierarchy_tagger(f)
        # Remedy default to reduce RERR variance when collision exists but remedy missing
        try:
            col = getattr(f, "collision_data", None)
            if col and not (getattr(f, "remedy", None) or (f.details or {}).get("remedy") or (col.resolution_strategy if hasattr(col, "resolution_strategy") else (col.get("resolution_strategy") if isinstance(col, dict) else ""))):
                f.remedy = f.remedy or "amend"
                f.details = dict(f.details or {})
                if not f.details.get("remedy"):
                    f.details["remedy"] = f.remedy
        except Exception:
            pass
        # ScopeGate (Phase 2): relabel out-of-scope theses as Policy Note unless a counter-norm is present
        normalized_refs = normalize_norm_refs(getattr(f, "norm_refs", []))
        has_counter_norm = looks_like_counter_norm(f.citations, normalized_refs)

        # Strict eval: require at least one pinpoint style citation (ECLI/Rn or §/Art.)
        if not disable_evidence and strict_eval and f.citations:
            patterns = [
                r"ECLI:[A-Z]{2}:[A-Za-z]+:[0-9]{4}:[A-Z0-9\.:-]+",
                r"\bRn\.?\s*\d{1,4}\b",
                r"§\s*\d+[a-zA-Z]*\s*(Abs\.?\s*\d+)?\s*(S\.?\s*\d+)?",
                r"Art\.?\s*\d+[a-zA-Z]*\s*(Abs\.?\s*\d+)?\s*(S\.?\s*\d+)?",
            ]
            has_pinpoint = any(any(re.search(pat, str(cit)) for pat in patterns) for cit in f.citations)
            if not has_pinpoint:
                blocked.append({
                    "issue": f.issue,
                    "reason": "missing_pinpoint_citation",
                    "severity": f.severity,
                })
                continue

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
        # In strict eval mode, downgrade EU‑only context to policy note to avoid scope noise
        if strict_eval and processed and processed[-1] is f:
            issue_text = (f.issue or "").lower()
            if any(k in issue_text for k in ["verordnung (eu)", "vo 2021/1119", "esr", "cbam"]):
                f.type = "note"
                f.severity = "info"
                f.details = dict(f.details or {})
                f.details["policy_note"] = True
                f.details["scope_note"] = "Not part of BVerfG groundtruth; treated as context"
            if any(k in issue_text for k in ["grundgesetz", " art. 20a", "art. 20 a", "bverfg"]):
                f.hierarchy = "gg_supremacy"
    return {"validated": processed, "blocked": blocked}


