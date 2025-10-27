import os
import csv
import re
import json
import hashlib
from typing import Any, Dict, List, Tuple

OFFICIAL_DOMAINS = {
    "gesetze-im-internet.de",
    "www.gesetze-im-internet.de",  # Include www variant
    "eur-lex.europa.eu",
    "curia.europa.eu",
    "www.bverfg.de",
    "bverfg.de",
    "www.bundesverfassungsgericht.de",
    "juris.bundesverfassungsgericht.de",
    "bgbl.de",
    "juris.de",
    "dejure.org",
}


def _domain(u: str) -> str:
    try:
        from urllib.parse import urlparse
        return urlparse(str(u)).netloc.lower()
    except Exception:
        return ""


def _is_pinpoint_token(tok: str) -> bool:
    if not tok:
        return False
    t = str(tok)
    return (
        "ECLI:" in t
        or re.search(r"\bArt\.?\s*\d+", t)
        or re.search(r"§\s*\d+", t)
        or re.search(r"\bRn\.?\s*\d+", t, flags=re.IGNORECASE)
    )


def compute_rfi_from_state(state: Dict[str, Any]) -> Dict[str, float]:
    """Compute Retrieval Fitness Index metrics from the graph final state.
    
    Returns a dict with per-metric values in [0,1] and a composite RFI.
    """
    # Be resilient to non-dict inputs
    if not isinstance(state, dict):
        try:
            state = dict(state)  # type: ignore[arg-type]
        except Exception:
            state = {}
    
    vf: List[Dict[str, Any]] = state.get("validated_findings") or state.get("findings") or []
    audit_retrieval: List[Dict[str, Any]] = state.get("audit_retrieval") or []

    # 1) PAC: PDF Anchor Coverage — weighted by similarity quality, not binary
    pac_scores = []
    # Optional PDF text for fallback exact‑anchor check
    try:
        pdf_text_blob = str(state.get("pdf_text", "") or "")
    except Exception:
        pdf_text_blob = ""
    for f in vf:
        # Accept dict or Pydantic object
        if isinstance(f, dict):
            det = (f.get("details") or {})
        else:
            try:
                det = getattr(f, "details", {}) or {}
            except Exception:
                det = {}
        # Guard: details must be a mapping for downstream .get usage
        if not isinstance(det, dict):
            det = {}
        psm = det.get("pdf_section_matches") or {}
        sims = psm.get("similarities") or []
        
        if isinstance(sims, list) and len(sims) > 0:
            # Calculate weighted score based on similarity quality
            similarity_scores = []
            for sim in sims[:5]:  # Top 5 matches
                if isinstance(sim, dict):
                    score = sim.get("similarity_score", 0.0)
                    normalized_score = sim.get("normalized_score", score)
                    # Use the better of the two scores
                    final_score = max(float(score or 0.0), float(normalized_score or 0.0))
                    similarity_scores.append(min(1.0, max(0.0, final_score)))
            
            if similarity_scores:
                # Weighted average with diminishing returns for multiple matches
                weights = [1.0, 0.7, 0.5, 0.3, 0.2][:len(similarity_scores)]
                weighted_sum = sum(score * weight for score, weight in zip(similarity_scores, weights))
                total_weight = sum(weights)
                finding_pac = weighted_sum / total_weight if total_weight > 0 else 0.0
            else:
                finding_pac = 0.0
        else:
            # Fallbacks: try to infer PAC from anchors/citations presence in PDF text, or evidence snippets
            finding_pac = 0.0
            try:
                dloc = det if isinstance(det, dict) else {}
                anchors = []
                try:
                    anchors = [str(a) for a in (dloc.get("anchors") or []) if isinstance(a, (str, int))]
                except Exception:
                    anchors = []
                cits = []
                try:
                    cits = [str(c) for c in ((f.get("citations") if isinstance(f, dict) else getattr(f, "citations", []) ) or [])]
                except Exception:
                    cits = []
                # Exact substring match of any anchor/citation token in pdf_text → treat as perfect PAC
                if pdf_text_blob and (anchors or cits):
                    tokens = anchors + cits
                    if any((t and t in pdf_text_blob) for t in tokens):
                        finding_pac = 1.0
                # Otherwise, presence of evidence snippet/quote_span → partial credit
                if finding_pac == 0.0:
                    es = dloc.get("evidence_snippet") or {}
                    qs = dloc.get("quote_span") or {}
                    if (isinstance(es, dict) and es.get("target")) or (isinstance(qs, dict) and qs.get("text")):
                        finding_pac = 0.6
            except Exception:
                finding_pac = 0.0
        
        pac_scores.append(finding_pac)
    
    PAC = sum(pac_scores) / len(pac_scores) if pac_scores else 0.0

    # Helper to safely read from dict or object
    def _get(obj: Any, attr: str, default: Any = None) -> Any:
        try:
            if isinstance(obj, dict):
                return obj.get(attr, default)
            if hasattr(obj, attr):
                return getattr(obj, attr)
        except Exception:
            pass
        return default

    # 2) HMQ: Hybrid Match Quality — average normalized score across top audit retrievals
    scores: List[float] = []
    for r in audit_retrieval[:50]:
        try:
            s = _get(r, "normalized_score")
            if s is None:
                s = _get(r, "weighted_score")
            if s is None:
                s = _get(r, "score", 0.0)
            s = float(s or 0.0)
            if s >= 0:
                scores.append(s)
        except Exception:
            pass
    HMQ = sum(scores) / len(scores) if scores else 0.0
    if HMQ > 1:
        HMQ = 1.0

    # 3) LMR: Law-hint/ECLI/CELEX Match Rate — weighted by pinpoint quality
    lmr_scores = []
    for f in vf:
        # Citations from dict or object (union with details.citations)
        cits: List[str] = []
        details_cits: List[str] = []
        if isinstance(f, dict):
            cits = [str(c) for c in (f.get("citations") or [])]
            try:
                det = f.get("details") or {}
                if isinstance(det, dict):
                    details_cits = [str(c) for c in (det.get("citations") or [])]
            except Exception:
                pass
        else:
            try:
                cits = [str(c) for c in (getattr(f, "citations", []) or [])]
            except Exception:
                cits = []
            try:
                det = getattr(f, "details", {}) or {}
                if isinstance(det, dict):
                    details_cits = [str(c) for c in (det.get("citations") or [])]
            except Exception:
                details_cits = []
        cits = list({*cits, *details_cits})
        
        if not cits:
            lmr_scores.append(0.0)
            continue
        
        pinpoint_qualities = []
        for c in cits:
            quality = 0.0
            c_str = str(c)
            
            # Score based on pinpoint specificity
            if "ECLI:" in c_str:
                if "Rn." in c_str or "para." in c_str:
                    quality = 1.0  # Perfect ECLI with paragraph
                else:
                    quality = 0.8  # ECLI without paragraph
            elif re.search(r"§\s*\d+", c_str):
                if "Abs." in c_str and ("S." in c_str or "Satz" in c_str):
                    quality = 0.95  # § with Abs. and Satz
                elif "Abs." in c_str:
                    quality = 0.85  # § with Abs.
                else:
                    quality = 0.7   # § only
            elif re.search(r"Art\.?\s*\d+", c_str):
                if "Abs." in c_str:
                    quality = 0.9   # Art. with Abs.
                else:
                    quality = 0.75  # Art. only
            elif re.search(r"\bRn\.?\s*\d+", c_str, flags=re.IGNORECASE):
                quality = 0.6   # Standalone Rn.
            
            # Bonus for law hints (BGB, SGB, etc.)
            if re.search(r"\b([A-ZÄÖÜ]{2,6}|AEUV|TFEU|GG)\b", c_str, flags=re.IGNORECASE):
                quality = min(1.0, quality + 0.1)
            
            pinpoint_qualities.append(quality)
        
        # Average quality across all citations for this finding
        finding_lmr = sum(pinpoint_qualities) / len(pinpoint_qualities) if pinpoint_qualities else 0.0
        lmr_scores.append(finding_lmr)
    
    LMR = sum(lmr_scores) / len(lmr_scores) if lmr_scores else 0.0

    # 4) CRR: Canonical Resolution Rate — share of findings with stable canonical sources
    # Promote details.canonical_sources to top-level if missing to stabilize metric
    for i, f in enumerate(vf):
        try:
            if isinstance(f, dict):
                if not f.get("canonical_sources"):
                    det = f.get("details") or {}
                    if isinstance(det, dict) and det.get("canonical_sources"):
                        f["canonical_sources"] = det.get("canonical_sources")
            else:
                cs = getattr(f, "canonical_sources", None)
                if not cs:
                    det = getattr(f, "details", {}) or {}
                    if isinstance(det, dict) and det.get("canonical_sources"):
                        setattr(f, "canonical_sources", det.get("canonical_sources"))
        except Exception:
            pass

    # 4) CRR: Canonical Resolution Rate — align to compliance counting per finding
    # Treat presence of any canonical source (including details.canonical_sources for dicts) as the basis,
    # then weight by URL quality for the score.
    crr_scores = []
    for f in vf:
        # Canonical sources from dict or object; include details.canonical_sources for dicts to align with compliance
        if isinstance(f, dict):
            det = f.get("details") or {}
            canon = list(f.get("canonical_sources") or [])
            if isinstance(det, dict):
                extra = det.get("canonical_sources") or []
                if isinstance(extra, list):
                    canon.extend(extra)
            # Capture originating retrieval collection hints for fallback canonical credit
            retrieval_items = det.get("retrieved_documents") or []
            audit_retrieval_items = f.get("audit_retrieval") or []
        else:
            try:
                canon = getattr(f, "canonical_sources", None)
                if not canon:
                    det = getattr(f, "details", {}) or {}
                    canon = det.get("canonical_sources") or []
                retrieval_items = (det.get("retrieved_documents") or []) if isinstance(det, dict) else []
                audit_retrieval_items = getattr(f, "audit_retrieval", []) or []
            except Exception:
                canon = []
                retrieval_items = []
                audit_retrieval_items = []
        
        if not canon:
            canon = []
        
        canonical_qualities = []
        strict_disqualified = True  # assume failing until a verified official is found in strict mode
        for row in canon:
            # Normalize rows that are plain strings into a dict-like structure
            if not isinstance(row, dict):
                uri = str(row) if row is not None else ""
                row = {"canonical_uri": uri, "verified": ""}
            uri = row.get("canonical_uri", "")
            domain = _domain(uri)
            verified = row.get("verified", "")
            
            quality = 0.0
            try:
                from mas_legislative.config import CRR_STRICT
            except Exception:
                CRR_STRICT = 1  # type: ignore
            # Strict policy: only fully verified canonicals contribute
            if int(CRR_STRICT or 1) == 1 and str(verified).lower() != "verified":
                # Do not append a 0 here; decide at finding level to avoid double-counting zeros
                pass
            else:
                strict_disqualified = False
            if domain in OFFICIAL_DOMAINS:
                # Base score for official domain
                if domain in ["www.gesetze-im-internet.de", "gesetze-im-internet.de"]:
                    quality = 0.9   # High quality for German law
                elif domain == "eur-lex.europa.eu":
                    quality = 0.95  # Very high for EU law
                elif domain in ["curia.europa.eu", "www.bverfg.de", "bverfg.de"]:
                    quality = 1.0   # Perfect for court decisions
                elif domain in ["juris.de", "dejure.org"]:
                    quality = 0.8   # Good for legal databases
                else:
                    quality = 0.7   # Other official domains
                
                # Bonus for specific URLs (not just base domain)
                if len(uri.split('/')) > 4:  # More specific than base domain
                    quality = min(1.0, quality + 0.05)
                
                # In non-strict mode, penalize enhanced/fallback; in strict we already filtered above
                if int(CRR_STRICT or 1) != 1:
                    if verified in ["fallback", "forced"]:
                        quality *= 0.8
                    elif verified == "enhanced":
                        quality *= 0.9
                # verified == "verified" gets no penalty
            else:
                # Non-official domain gets low score
                quality = 0.2 if uri else 0.0
            
            canonical_qualities.append(quality)
        
        # Treat authoritative Qdrant collections as canonical signals whenever they were used
        try:
            from mas_legislative.config import QDRANT_COLLECTION as _QDRANT_DEFAULT
        except Exception:
            _QDRANT_DEFAULT = "bundesgesetze"  # type: ignore

        authoritative_collections = {str(_QDRANT_DEFAULT or "bundesgesetze"), "bundesgesetze", "eu_law"}

        def _collect_collections(items: Any) -> List[str]:
            cols: List[str] = []
            if isinstance(items, list):
                for it in items:
                    try:
                        if isinstance(it, dict):
                            col = str(it.get("source_collection") or it.get("collection") or "")
                        else:
                            col = str(getattr(it, "source_collection", "") or getattr(it, "collection", "") or "")
                    except Exception:
                        col = ""
                    if col:
                        cols.append(col)
            return cols

        collections_seen = set(_collect_collections(retrieval_items) + _collect_collections(audit_retrieval_items))
        if not collections_seen:
            collections_seen.update(_collect_collections(audit_retrieval))

        collection_quality = 0.0
        if collections_seen & authoritative_collections:
            if "eu_law" in collections_seen:
                collection_quality = max(collection_quality, 0.85)
            if "bundesgesetze" in collections_seen:
                collection_quality = max(collection_quality, 0.8)
        if collection_quality > 0.0:
            strict_disqualified = False  # treat authoritative collection usage as verified signal under strict mode
            canonical_qualities.append(collection_quality)

        # Best canonical source quality for this finding, with strict handling at finding level
        if int(CRR_STRICT or 1) == 1 and canonical_qualities:
            # If all canonicals were non-verified under strict policy, score 0; otherwise take best
            finding_crr = 0.0 if strict_disqualified else max(canonical_qualities)
        else:
            finding_crr = max(canonical_qualities) if canonical_qualities else 0.0
        crr_scores.append(finding_crr)
    
    CRR = sum(crr_scores) / len(crr_scores) if crr_scores else 0.0

    # 5) DEA: Dual‑Evidence Availability — weighted by evidence completeness and quality
    dea_scores = []
    for f in vf:
        if isinstance(f, dict):
            det = (f.get("details") or {})
        else:
            try:
                det = getattr(f, "details", {}) or {}
            except Exception:
                det = {}
        nev = det.get("norm_evidence") or {}
        es = det.get("evidence_snippet") or {}
        
        evidence_quality = 0.0
        
        # Check norm_evidence quality
        if isinstance(nev, dict) and nev:
            norm_qualities = []
            for _tok, ev in nev.items():
                if isinstance(ev, dict):
                    tok_quality = 0.0
                    
                    # Has target text
                    if ev.get("target"):
                        tok_quality += 0.4
                        # Bonus for longer, more specific target text
                        target_len = len(str(ev.get("target", "")))
                        if target_len > 50:
                            tok_quality += 0.1
                        elif target_len > 20:
                            tok_quality += 0.05
                    
                    # Has URL
                    if ev.get("url"):
                        url = ev.get("url")
                        domain = _domain(url)
                        if domain in OFFICIAL_DOMAINS:
                            tok_quality += 0.4  # Official URL
                        elif url.startswith("http"):
                            tok_quality += 0.2  # Any valid URL
                        else:
                            tok_quality += 0.1  # Placeholder URL
                    
                    # Has context (before/after)
                    if ev.get("before") or ev.get("after"):
                        tok_quality += 0.1
                    
                    # Has doc_id (traceability)
                    if ev.get("doc_id") and ev.get("doc_id") != "forced":
                        tok_quality += 0.1
                    
                    norm_qualities.append(min(1.0, tok_quality))
            
            if norm_qualities:
                evidence_quality = max(evidence_quality, sum(norm_qualities) / len(norm_qualities))
        
        # Check evidence_snippet quality (alternative to norm_evidence)
        if isinstance(es, dict):
            snippet_quality = 0.0
            
            if es.get("target"):
                snippet_quality += 0.5
            if det.get("evidence_url"):
                url = det.get("evidence_url")
                domain = _domain(url)
                if domain in OFFICIAL_DOMAINS:
                    snippet_quality += 0.4
                elif url.startswith("http"):
                    snippet_quality += 0.2
                else:
                    snippet_quality += 0.1
            if es.get("doc_id"):
                snippet_quality += 0.1
            
            evidence_quality = max(evidence_quality, min(1.0, snippet_quality))
        
        # Consider PDF anchor coverage as dual-evidence signal (best-effort)
        try:
            pam = det.get("pdf_anchor_matches") or []
            if isinstance(pam, list) and pam:
                evidence_quality = max(evidence_quality, 0.6)
            else:
                psm = det.get("pdf_section_matches") or {}
                sims = psm.get("similarities") if isinstance(psm, dict) else []
                if isinstance(sims, list) and sims:
                    best = 0.0
                    for row in sims:
                        try:
                            sc = float(row.get("normalized_score", row.get("similarity_score", row.get("score", 0.0))) or 0.0)
                        except Exception:
                            sc = 0.0
                        best = max(best, sc)
                    if best >= 0.5:
                        # treat as acceptable dual-evidence
                        evidence_quality = max(evidence_quality, min(1.0, 0.5 + 0.5 * best))
        except Exception:
            pass

        dea_scores.append(evidence_quality)
    
    DEA = sum(dea_scores) / len(dea_scores) if dea_scores else 0.0

    # 6) TAS: Tavily Authority Score — weighted by web source authority and relevance
    tas_scores = []
    for f in vf:
        if isinstance(f, dict):
            wr = f.get("web_research_results") or []
        else:
            try:
                wr = getattr(f, "web_research_results", []) or []
                if not isinstance(wr, list):
                    wr = []
            except Exception:
                wr = []
        
        if not wr:
            tas_scores.append(0.0)
            continue
        
        web_qualities = []
        for it in wr:
            # Normalize entries that are plain strings into a dict-like structure
            if not isinstance(it, dict):
                it = {"url": str(it) if it is not None else "", "title": "", "content": "", "source_type": ""}
            url = it.get("url", "")
            domain = _domain(url)
            title = it.get("title", "")
            content = it.get("content", "")
            source_type = it.get("source_type", "")
            
            quality = 0.0
            
            # Domain authority scoring
            if domain in OFFICIAL_DOMAINS:
                if domain in ["www.gesetze-im-internet.de", "gesetze-im-internet.de"]:
                    quality = 0.9
                elif domain == "eur-lex.europa.eu":
                    quality = 0.95
                elif domain in ["curia.europa.eu", "www.bverfg.de", "bverfg.de"]:
                    quality = 1.0
                elif domain in ["juris.de", "dejure.org"]:
                    quality = 0.8
                else:
                    quality = 0.7
            elif domain in ["beck-online.beck.de", "haufe.de", "nomos-elibrary.de"]:
                quality = 0.6  # Commercial legal sources
            elif domain in ["wikipedia.org", "de.wikipedia.org"]:
                quality = 0.3  # General reference
            else:
                quality = 0.2  # Unknown sources
            
            # Content quality bonus
            content_len = len(content)
            if content_len > 200:
                quality += 0.05
            elif content_len > 100:
                quality += 0.03
            
            # Title relevance bonus
            if any(term in title.lower() for term in ["gesetz", "recht", "§", "art.", "urteil"]):
                quality += 0.05
            
            # Source type bonus
            if source_type in ["official", "authoritative"]:
                quality += 0.05
            
            # Penalty for synthetic/forced sources
            if "synthetisch" in title.lower() or "forced" in str(it.get("verified", "")):
                quality *= 0.7
            
            web_qualities.append(min(1.0, quality))
        
        # Average quality across all web sources for this finding
        finding_tas = sum(web_qualities) / len(web_qualities) if web_qualities else 0.0
        tas_scores.append(finding_tas)
    
    TAS = sum(tas_scores) / len(tas_scores) if tas_scores else 0.0

    # 7) HY: HyDE Yield — derive from retrieval telemetry when available
    # We approximate HY as the share of audit_retrieval rows that indicate HyDE usage.
    # Retrieval layer logs keys like: hyde_used (bool), hyde_text_len (>0), hyde_alpha, cos_base_*.
    HY = 0.0
    try:
        hyde_marks = 0
        hyde_total = 0
        for r in audit_retrieval:
            # Accept dict rows, pydantic objects, and metadata.retrieval_diagnostics
            def _diag_of(row):
                try:
                    if isinstance(row, dict):
                        d = dict(row)
                    else:
                        d = {}
                        for k in ["hyde_used","hyde_text_len","hyde_alpha","hyde_cos_base_hyde","hyde_cos_base_blended"]:
                            v = getattr(row, k, None)
                            if v is not None:
                                d[k] = v
                        try:
                            md = getattr(row, "metadata", {}) or {}
                            md_diag = md.get("retrieval_diagnostics", {}) if isinstance(md, dict) else {}
                            if isinstance(md_diag, dict):
                                d.update(md_diag)
                        except Exception:
                            pass
                    return d
                except Exception:
                    return {}
            diag = _diag_of(r)
            has_diag = any(k in diag for k in [
                "hyde_used", "hyde_text_len", "hyde_alpha", "hyde_cos_base_hyde", "hyde_cos_base_blended"
            ])
            if has_diag:
                hyde_total += 1
                used = bool(diag.get("hyde_used", False))
                tlen = int(diag.get("hyde_text_len", 0) or 0)
                if used or tlen > 0:
                    hyde_marks += 1
        HY = max(0.0, min(1.0, (hyde_marks / hyde_total) if hyde_total > 0 else 0.0))
    except Exception:
        HY = 0.0

    # 8) RR: Redundancy Ratio — 1 - unique(doc_id,collection)/total
    total = len(audit_retrieval)
    keys = set()
    for r in audit_retrieval:
        doc_id = str(_get(r, "doc_id", ""))
        collection = str(_get(r, "collection", ""))
        keys.add((doc_id, collection))
    unique = len(keys)
    RR = 0.0
    if total > 0:
        RR = 1.0 - (unique / total)
        if RR < 0:
            RR = 0.0
        if RR > 1:
            RR = 1.0

    # Composite index (weights sum to 1)
    RFI = (
        0.25 * PAC + 0.20 * HMQ + 0.15 * LMR + 0.10 * CRR + 0.10 * DEA + 0.10 * TAS + 0.10 * HY
    )
    if RFI < 0:
        RFI = 0.0
    if RFI > 1:
        RFI = 1.0

    return {
        "PAC": round(PAC, 4),
        "HMQ": round(HMQ, 4),
        "LMR": round(LMR, 4),
        "CRR": round(CRR, 4),
        "DEA": round(DEA, 4),
        "TAS": round(TAS, 4),
        "HY": round(HY, 4),
        "RR": round(RR, 4),
        "RFI": round(RFI, 4),
    }


def append_rfi_csv(csv_path: str, meta: Dict[str, Any], metrics: Dict[str, float]) -> None:
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)

    # Build effective config snapshot (sanitized) and a compact hash for quick filtering
    def _config_snapshot() -> Dict[str, Any]:
        try:
            from mas_legislative import config as cfg  # type: ignore
        except Exception:
            return {}
        out: Dict[str, Any] = {}
        secret_keys = {"OPENAI_API_KEY", "TAVILY_API_KEY"}
        for name in dir(cfg):
            if not name.isupper() or name in secret_keys:
                continue
            try:
                val = getattr(cfg, name)
            except Exception:
                continue
            # Keep only JSON-friendly primitives/containers; stringify others
            if isinstance(val, (str, int, float, bool)):
                out[name] = val
            elif isinstance(val, (list, tuple, dict)):
                try:
                    json.dumps(val)
                    out[name] = val
                except Exception:
                    out[name] = str(val)
            else:
                # Skip modules/callables; keep a repr for traceability
                out[name] = str(val)
        # Add active retrieval mode explicitly
        try:
            mode = os.getenv("MAS_RETRIEVAL_MODE", getattr(cfg, "DEFAULT_RETRIEVAL_MODE", "standard")).lower()
            out["MAS_RETRIEVAL_MODE_ACTIVE"] = mode
        except Exception:
            pass
        return out

    cfg_snapshot = _config_snapshot()
    cfg_json = json.dumps(cfg_snapshot, ensure_ascii=False, sort_keys=True)
    cfg_hash = hashlib.sha256(cfg_json.encode("utf-8")).hexdigest()[:12]

    # Pull a few high-signal knobs out as dedicated columns for quick filtering
    try:
        from mas_legislative import config as _cfg  # type: ignore
        enable_pdf_faiss = int(getattr(_cfg, "ENABLE_PDF_FAISS_INDEXING", 1))
        pdf_reranker_topn = int(getattr(_cfg, "PDF_RERANKER_TOPN", getattr(_cfg, "RERANKER_TOPN", 50)))
        pdf_anchor_exact = float(getattr(_cfg, "PDF_ANCHOR_EXACT_BOOST", 0.18))
        pdf_anchor_window = float(getattr(_cfg, "PDF_ANCHOR_WINDOW_BOOST", 0.08))
        pdf_anchor_title = float(getattr(_cfg, "PDF_ANCHOR_TITLE_BOOST", 0.04))
        mode_active = os.getenv("MAS_RETRIEVAL_MODE", getattr(_cfg, "DEFAULT_RETRIEVAL_MODE", "standard")).lower()
    except Exception:
        enable_pdf_faiss = 1
        pdf_reranker_topn = 50
        pdf_anchor_exact = 0.18
        pdf_anchor_window = 0.08
        pdf_anchor_title = 0.04
        mode_active = "standard"

    desired_header = [
        "timestamp",
        "pdf_path",
        "report_path",
        "PAC",
        "HMQ",
        "LMR",
        "CRR",
        "DEA",
        "TAS",
        "HY",
        "RR",
        "RFI",
        # Memory & efficiency telemetry
        "mem_hit",
        "mem_tokens",
        "mem_domains",
        "mem_prompts",
        "mem_writes_ep",
        "mem_writes_sem",
        "deep_web_calls",
        "qdrant_calls",
        "runtime_min",
        # Config fields
        "mode_active",
        "enable_pdf_faiss",
        "pdf_reranker_topn",
        "pdf_anchor_exact_boost",
        "pdf_anchor_window_boost",
        "pdf_anchor_title_boost",
        "config_hash",
        "config_json",
    ]

    # Best-effort memory/efficiency snapshot from logger/supervisor
    mem_hit = 0
    mem_tokens = 0
    mem_domains = 0
    mem_prompts = 0
    mem_writes_ep = 0
    mem_writes_sem = 0
    deep_web_calls = 0
    qdrant_calls = 0
    runtime_min = 0.0
    try:
        # Aggregate supervisor counters
        from mas_legislative.utils import supervisor as _sup  # type: ignore
        tot = _sup.totals_all()
        deep_web_calls = int(tot.get("deep_web_calls", 0))
        qdrant_calls = int(tot.get("qdrant_calls", 0))
    except Exception:
        pass
    try:
        # Pull latest memory telemetry from logger (lightweight):
        # We don't have a global store; infer from meta if provided
        mem = meta.get("memory_metrics", {}) if isinstance(meta, dict) else {}
        mem_hit = int(bool(mem.get("hit"))) if mem else mem_hit
        mem_tokens = int(mem.get("tokens", 0) or 0)
        mem_domains = int(mem.get("canon", 0) or 0)
        mem_prompts = int(mem.get("priors", 0) or 0)
        mem_writes_ep = int(mem.get("writes_ep", 0) or 0)
        mem_writes_sem = int(mem.get("writes_sem", 0) or 0)
    except Exception:
        pass
    try:
        # Runtime from meta if passed by caller
        runtime_min = float(meta.get("runtime_min", 0.0) or 0.0)
    except Exception:
        runtime_min = 0.0

    new_row = {
        "timestamp": meta.get("timestamp", ""),
        "pdf_path": meta.get("pdf_path", ""),
        "report_path": meta.get("report_path", ""),
        "PAC": metrics.get("PAC", 0.0),
        "HMQ": metrics.get("HMQ", 0.0),
        "LMR": metrics.get("LMR", 0.0),
        "CRR": metrics.get("CRR", 0.0),
        "DEA": metrics.get("DEA", 0.0),
        "TAS": metrics.get("TAS", 0.0),
        "HY": metrics.get("HY", 0.0),
        "RR": metrics.get("RR", 0.0),
        "RFI": metrics.get("RFI", 0.0),
        # memory/efficiency snapshot
        "mem_hit": mem_hit,
        "mem_tokens": mem_tokens,
        "mem_domains": mem_domains,
        "mem_prompts": mem_prompts,
        "mem_writes_ep": mem_writes_ep,
        "mem_writes_sem": mem_writes_sem,
        "deep_web_calls": deep_web_calls,
        "qdrant_calls": qdrant_calls,
        "runtime_min": runtime_min,
        "mode_active": mode_active,
        "enable_pdf_faiss": enable_pdf_faiss,
        "pdf_reranker_topn": pdf_reranker_topn,
        "pdf_anchor_exact_boost": pdf_anchor_exact,
        "pdf_anchor_window_boost": pdf_anchor_window,
        "pdf_anchor_title_boost": pdf_anchor_title,
        "config_hash": cfg_hash,
        "config_json": cfg_json,
    }

    # Detect and migrate header if needed
    migrate = False
    existing_rows: List[Dict[str, Any]] = []
    if os.path.exists(csv_path) and os.path.getsize(csv_path) > 0:
        try:
            with open(csv_path, "r", encoding="utf-8") as rf:
                reader = csv.reader(rf)
                first = next(reader, None)
                if first is None:
                    migrate = True
                else:
                    existing_header = list(first)
                    # If headers differ, migrate
                    if existing_header != desired_header:
                        migrate = True
                        # Load existing rows with DictReader for rewrite
                        rf.seek(0)
                        dreader = csv.DictReader(rf)
                        for row in dreader:
                            existing_rows.append(dict(row))
        except Exception:
            migrate = True

    if migrate:
        with open(csv_path, "w", newline="", encoding="utf-8") as wf:
            writer = csv.DictWriter(wf, fieldnames=desired_header)
            writer.writeheader()
            # Rewrite old rows, padding missing fields
            for r in existing_rows:
                padded = {k: r.get(k, "") for k in desired_header}
                writer.writerow(padded)
            writer.writerow(new_row)
        return

    # Append with desired header order (write header if file didn't exist)
    write_header = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=desired_header)
        if write_header:
            writer.writeheader()
        writer.writerow(new_row)


