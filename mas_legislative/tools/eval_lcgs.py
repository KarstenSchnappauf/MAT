import os
import csv
import json
import importlib.util
from typing import List, Dict, Any
import re
import hashlib
import random
import numpy as np


PROJECT_ROOT = "/Users/karsten/MAT"
LCLS_MODULE_PATH = os.path.join(PROJECT_ROOT, "Eval", "lcgs.py")


def _load_lcgs_module():
    """Dynamically load the LCGS module from Eval/lcgs.py using an absolute path."""
    spec = importlib.util.spec_from_file_location("lcgs", LCLS_MODULE_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load LCGS module from {LCLS_MODULE_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[attr-defined]
    return module


def _load_pdf_text(pdf_path: str) -> str:
    from mas_legislative.tools.pdf_loader import load_pdf
    return load_pdf(pdf_path)


def _ensure_gold_faiss(text: str, pdf_path: str) -> None:
    from mas_legislative.tools.faiss_pdf_store import load_pdf_to_faiss
    load_pdf_to_faiss(text, pdf_path)


def _search_gold_sections(query: str, top_k: int = 8) -> List[Dict[str, Any]]:
    # Hybrid: dense + sparse + BM25-lite reranking; optional cross-encoder reranking when available
    from mas_legislative.tools.faiss_pdf_store import search_pdf_hybrid
    results = search_pdf_hybrid(query, top_k=max(12, top_k))
    # Optional cross-encoder rerank (guarded)
    try:
        if os.getenv("ENABLE_CROSS_ENCODER_RERANK", "0") == "1":
            from sentence_transformers import CrossEncoder  # type: ignore
            model_name = os.getenv("CROSS_ENCODER_MODEL", "BAAI/bge-reranker-base")
            ce = CrossEncoder(model_name)
            pairs = [[query, r.get("content", "")] for r in results]
            scores = ce.predict(pairs)
            for i, s in enumerate(scores):
                results[i]["normalized_score"] = float(s)
            results.sort(key=lambda x: x.get("normalized_score", 0.0), reverse=True)
    except Exception:
        pass
    return results[:top_k]


def _to_dict(obj: Any) -> Dict[str, Any]:
    """Convert Pydantic models or arbitrary objects to dicts safely."""
    if hasattr(obj, "dict"):
        return obj.dict()
    if isinstance(obj, dict):
        return obj
    # Fallback to JSON serialization if possible
    try:
        return json.loads(json.dumps(obj))
    except Exception:
        return {"value": str(obj)}


def _map_severity(mas_finding: Dict[str, Any]) -> str:
    """Map MAS severities to LCGS severities: critical|major|minor."""
    # Prefer collision severity when available
    col = mas_finding.get("collision_data") or {}
    sev = (col.get("collision_severity") or mas_finding.get("severity") or "").lower()
    if sev in ("critical",):
        return "critical"
    if sev in ("high", "error"):
        return "major"
    if sev in ("medium", "low", "info", "warning"):
        return "minor"
    return "major"


def _infer_type(mas_finding: Dict[str, Any]) -> str:
    """Infer LCGS type from MAS finding."""
    if mas_finding.get("collision_data"):
        return "collision"
    # Default to gap for non-collision issues
    return "gap"


def _extract_refs(mas_finding: Dict[str, Any]) -> List[str]:
    refs = []
    for ref in mas_finding.get("norm_refs", []) or []:
        if isinstance(ref, dict):
            full = ref.get("full_citation") or ref.get("law_name")
            if full:
                refs.append(full)
        else:
            # Pydantic model
            full = getattr(ref, "full_citation", None) or getattr(ref, "law_name", None)
            if full:
                refs.append(full)
    return refs


def _extract_doctrine(mas_finding: Dict[str, Any]) -> List[str]:
    col = mas_finding.get("collision_data") or {}
    doctrine = col.get("applicable_principles") or []
    if isinstance(doctrine, list):
        return doctrine
    return [str(doctrine)] if doctrine else []


def _extract_remedy(mas_finding: Dict[str, Any]) -> str:
    col = mas_finding.get("collision_data") or {}
    return col.get("resolution_strategy") or mas_finding.get("details", {}).get("remedy", "")


def _infer_hierarchy_from_refs(refs: List[str], mas_finding: Dict[str, Any]) -> str:
    refs_lower = " ".join(refs).lower()
    if any(k in refs_lower for k in ["grundgesetz", " gg ", " art.  "]):
        return "gg_supremacy"
    if any(k in refs_lower for k in ["eu", "richtlinie", "verordnung", "charter of fundamental rights", "cfr"]):
        return "eu_primacy"
    # Fallback by collision type
    col = mas_finding.get("collision_data") or {}
    if (col.get("collision_type") or "").lower() == "vertical":
        return "gg_supremacy"
    if (col.get("collision_type") or "").lower() == "cross_system":
        return "eu_primacy"
    return ""


def _extract_citations(mas_finding: Dict[str, Any], refs: List[str]) -> List[str]:
    # Prefer explicit citations from details or web research results
    details = mas_finding.get("details", {}) or {}
    cits = []
    # Read top-level citations as well (mapping-robustness)
    if isinstance(mas_finding.get("citations"), list):
        cits.extend([str(c) for c in mas_finding["citations"]])
    if isinstance(details.get("citations"), list):
        cits.extend([str(c) for c in details["citations"]])
    for wr in mas_finding.get("web_research_results", []) or []:
        if isinstance(wr, dict) and wr.get("citation"):
            cits.append(str(wr["citation"]))
    # If anchors exist in details, treat them as pinpoint-style citations
    anchors = []
    if isinstance(details.get("anchors"), list):
        anchors = [str(a) for a in details.get("anchors") if isinstance(a, (str, int))]
    # Extract potential anchors from pdf_section_matches section titles
    psm = details.get("pdf_section_matches") or {}
    section_titles: List[str] = []
    if isinstance(psm, dict):
        for key in ("similarities", "focus_areas"):
            for item in (psm.get(key) or []):
                if isinstance(item, dict):
                    # keys may be 'pdf_section' or 'section' or 'section_title'
                    for k in ("pdf_section", "section", "section_title", "title"):
                        val = item.get(k)
                        if isinstance(val, str):
                            section_titles.append(val)
    # Parse anchors from titles
    def _parse_anchor(title: str) -> str:
        tl = title.strip()
        m_para = re.search(r"§\s*(\d+[a-zA-Z]?)", tl)
        if m_para:
            par = m_para.group(1)
            abs_m = re.search(r"(?:\(|Abs\.?\s*)(\d+)\)?", tl)
            satz_m = re.search(r"Satz\s*(\d+)|S\.?\s*(\d+)", tl)
            anchor = f"§{par}"
            if abs_m:
                anchor += f"({abs_m.group(1)})"
            if satz_m:
                s = satz_m.group(1) or satz_m.group(2)
                anchor += f"s{s}"
            return anchor
        m_art = re.search(r"Art\.?\s*(\d+[a-zA-Z]?)", tl)
        if m_art:
            art = m_art.group(1)
            par_m = re.search(r"\((\d+)\)", tl)
            anchor = f"art{art}"
            if par_m:
                anchor += f"({par_m.group(1)})"
            return anchor
        return ""
    anchors_from_titles = [a for a in (_parse_anchor(t) for t in section_titles) if a]
    if anchors_from_titles:
        anchors.extend(anchors_from_titles)
    # Deduplicate while preserving order
    seen = set()
    anchors = [x for x in anchors if not (x in seen or seen.add(x))]
    if anchors:
        cits.extend(anchors)
    # Filter out non-pinpoint/technical tokens (e.g., Qdrant-ID)
    def _is_pinpoint(tok: str) -> bool:
        tl = tok.lower()
        if "qdrant-id" in tl:
            return False
        return bool(re.search(r"ecli:|\brn\.?|rdnr|randnummer|art\.?\s*\d+|§\s*\d+", tl))
    cits = [c for c in cits if _is_pinpoint(str(c))]
    # If nothing, fall back to parsed anchors from titles or minimal refs
    if not cits:
        # Try to parse a pinpoint from refs (very conservative)
        for r in refs:
            m_para = re.search(r"§\s*\d+", r)
            m_art = re.search(r"Art\.?\s*\d+", r)
            if m_para:
                cits = [m_para.group(0)]
                break
            if m_art:
                cits = [m_art.group(0)]
                break
    return cits


def convert_mas_findings_to_lcgs(preds: List[Any]) -> List[Any]:
    """
    Convert MAS findings (Pydantic models or dicts) to LCGS Finding dataclasses.
    Returns a list of lcgs.Finding instances.
    """
    lcgs = _load_lcgs_module()
    out: List[Any] = []
    for idx, f in enumerate(preds):
        f_dict = _to_dict(f)
        # Exclude policy notes from LCGS scoring
        if (f_dict.get("type") or "").lower() == "note" or f_dict.get("details", {}).get("policy_note"):
            continue
        refs = _extract_refs(f_dict)
        doctrine = _extract_doctrine(f_dict)
        severity = _map_severity(f_dict)
        f_type = _infer_type(f_dict)
        remedy = _extract_remedy(f_dict)
        citations = _extract_citations(f_dict, refs)
        hierarchy = _infer_hierarchy_from_refs(refs, f_dict)
        confidence = float(f_dict.get("confidence", 0.0))

        # Optional fields
        # Mapping-robustness: read top-level timeframe/remedy/hierarchy if present
        timeframe = str(f_dict.get("timeframe") or f_dict.get("details", {}).get("timeframe", ""))
        remedy = remedy or str(f_dict.get("remedy", ""))
        if not hierarchy:
            hierarchy = str(f_dict.get("hierarchy", ""))
        scope_penalty = int(f_dict.get("details", {}).get("scope_penalty", 0) or 0)

        out.append(
            lcgs.Finding(
                id=f"P{idx+1}",
                type=f_type,
                refs=refs,
                doctrine=doctrine,
                severity=severity,
                confidence=confidence,
                remedy=remedy,
                timeframe=timeframe,
                citations=citations,
                hierarchy=hierarchy,
                temporal_valid=None,
                scope_penalty=scope_penalty,
                meta={"source_issue": f_dict.get("issue", "")},
            )
        )
    return out





def compute_lcgs_from_findings(preds: List[Any], golds: List[Any]) -> Dict[str, Any]:
    lcgs = _load_lcgs_module()
    # Exclude EU-context policy notes from scoring
    def _filter(lst):
        out = []
        for f in lst:
            d = _to_dict(f)
            if (d.get("type") == "note") and any(k in (d.get("issue", "").lower()) for k in ["verordnung (eu)", "vo 2021/1119", "esr", "cbam"]):
                continue
            out.append(f)
        return out
    return lcgs.compute_lcgs(_filter(preds), _filter(golds))


def compute_lcgs_from_pred_and_gold_findings(preds_findings: List[Any], gold_findings: List[Any]) -> Dict[str, Any]:
    """Compute LCGS when both predictions and gold are MAS findings (objects/dicts)."""
    preds = convert_mas_findings_to_lcgs(preds_findings)
    golds = convert_mas_findings_to_lcgs(gold_findings)
    return compute_lcgs_from_findings(preds, golds)


def _pred_findings_to_section_checks(preds_findings: List[Any], gold_index: Dict[str, Any] = None) -> Dict[str, Any]:
    """Build query items for content-only gold and provide coverage counters.

    Returns a dict with keys:
      - items: List[query-items]
      - eligible_findings: int (in-scope findings that produced queries)
      - total_findings: int (predictions considered)
      - total_queries: int (generated queries)
    """
    items: List[Dict[str, Any]] = []
    # Per requirement: no global de-duplication across findings; only within each finding
    eligible_findings = 0
    total_findings = 0

    # Detect if the gold is a BVerfG judgment (German Constitutional Court)
    gold_meta = (gold_index or {}).get("meta", {}) if isinstance(gold_index, dict) else {}
    ecli = (gold_meta.get("ecli") or "").upper()
    is_bverfg = "BVERFG" in ecli or "ECLI:DE:BVERFG" in ecli

    # Helper: determine if a finding is purely EU‑law oriented (no GG cues)
    def _is_pure_eu(refs: List[str], cits: List[str], issue: str) -> bool:
        txt = " ".join((refs or []) + (cits or []) + [issue or ""]).lower()
        eu_tokens = ["vo (eu)", "verordnung (eu)", "richtlinie (eu)", "celex", "aeuv", "tfeu", "charta der grundrechte", "cfr"]
        gg_tokens = ["grundgesetz", " art.", "art.", "gg", "artikel"]
        has_eu = any(tok in txt for tok in eu_tokens)
        has_gg = any(tok in txt for tok in gg_tokens)
        # treat as pure EU if it has EU tokens and lacks GG cues
        return has_eu and not has_gg

    def _bridge_tokens_for_case_law(cits: List[str], refs: List[str], issue: str) -> List[str]:
        bridge: List[str] = []
        try:
            txt = " ".join((cits or []) + (refs or []) + [issue or ""]).lower()
            # Always consider Grundgesetz Art. 20a mapping if climate context
            if any(k in txt for k in ["klima", "co2", "emission", "ksg", "klimaschutz"]):
                if ("art" in txt and "20a" in txt) or ("grundgesetz" in txt) or ("gg" in txt):
                    bridge.extend(["BVerfG", "Art. 20a GG", "Randnummer", "Rn."])
                else:
                    bridge.extend(["BVerfG", "Klimabeschluss", "Art. 20a GG", "Rn."])
            # If explicit article/paragraph cites exist, add generic case-law cues
            if any(t for t in (cits or []) if ("art" in str(t).lower() or "§" in str(t))):
                bridge.extend(["BVerfG", "Urteil", "Rn."])
            # Include ECLI / case number from gold if available
            if isinstance(gold_index, dict):
                meta = gold_index.get("meta", {}) or {}
                ecli = meta.get("ecli") or ""
                case_no = meta.get("case_numbers") or ""
                if ecli:
                    bridge.append(ecli)
                if case_no:
                    bridge.append(case_no)
        except Exception:
            pass
        # Deduplicate and keep short
        out: List[str] = []
        seen: set = set()
        for t in bridge:
            key = str(t).strip()
            if key and key not in seen:
                seen.add(key)
                out.append(key)
        return out[:4]

    # Minimum query budget per finding (configurable; default 8, cap 12)
    min_queries_per_finding = int(os.getenv("MIN_QUERIES_PER_FINDING", "8"))
    max_queries_per_finding = int(os.getenv("MAX_QUERIES_PER_FINDING", "12"))

    for f in preds_findings:
        d = _to_dict(f)
        # Include gap findings as eligible even if unanchored to avoid N/E; we'll synthesize minimal queries from issue text
        is_gap = (d.get("type") or "").lower() == "gap"
        refs = _extract_refs(d)
        citations = _extract_citations(d, refs)
        details = d.get("details", {}) or {}
        has_anchors = isinstance(details.get("anchors"), list) and len(details.get("anchors") or []) > 0
        # Count this finding for coverage regardless of anchors; only skip if issue is effectively empty and no tokens available
        issue_text = str(d.get("issue", "")).strip()
        if not (refs or citations or has_anchors) and len(issue_text) < 5:
            # truly unevaluable item (no content to form even a fallback query)
            continue
        total_findings += 1
        # refs/citations already computed above
        # If gold is BVerfG and finding is purely EU‑oriented, skip it to avoid false negatives,
        # because BVerfG reviews only against the German Constitution (GG).
        if is_bverfg and _is_pure_eu(refs, citations, d.get("issue", "")):
            continue
        # Extract additional anchors to use as precise query tokens
        anchors: List[str] = []
        details = d.get("details", {}) or {}
        if isinstance(details.get("anchors"), list):
            anchors.extend([str(a) for a in details.get("anchors") if isinstance(a, (str, int))])
        # Reuse the parsing from citations helper by inspecting pdf_section_matches
        psm = details.get("pdf_section_matches") or {}
        if isinstance(psm, dict):
            for key in ("similarities", "focus_areas"):
                for item in (psm.get(key) or []):
                    if isinstance(item, dict):
                        for k in ("pdf_section", "section", "section_title", "title"):
                            val = item.get(k)
                            if isinstance(val, str):
                                # parse anchor from section title
                                tl = val.strip()
                                m_para = re.search(r"§\s*(\d+[a-zA-Z]?)", tl)
                                if m_para:
                                    par = m_para.group(1)
                                    abs_m = re.search(r"(?:\(|Abs\.?\s*)(\d+)\)?", tl)
                                    satz_m = re.search(r"Satz\s*(\d+)|S\.?\s*(\d+)", tl)
                                    anch = f"§{par}"
                                    if abs_m:
                                        anch += f"({abs_m.group(1)})"
                                    if satz_m:
                                        s = satz_m.group(1) or satz_m.group(2)
                                        anch += f"s{s}"
                                    anchors.append(anch)
                                else:
                                    m_art = re.search(r"Art\.?\s*(\d+[a-zA-Z]?)", tl)
                                    if m_art:
                                        art = m_art.group(1)
                                        par_m = re.search(r"\((\d+)\)", tl)
                                        anch = f"art{art}"
                                        if par_m:
                                            anch += f"({par_m.group(1)})"
                                        anchors.append(anch)
        # de-duplicate anchors
        if anchors:
            seen_a = set()
            anchors = [x for x in anchors if not (x in seen_a or seen_a.add(x))]
        issue = d.get("issue", "")
        # Prioritize pinpoint cues: ECLI / Rn / Art / §
        def _pinpoint_only(cits: List[str]) -> List[str]:
            keep: List[str] = []
            for c in cits or []:
                cl = c.lower()
                if any(k in cl for k in ["ecli:", "rn", "rdnr", "randnummer", "art.", "art ", "§"]):
                    keep.append(c)
            return keep
        pin = _pinpoint_only(citations)
        # Build multiple micro-queries (6–10) per finding
        base_tokens: List[List[str]] = []
        # 1) Pure pinpoint
        if pin:
            base_tokens.append(pin[:2])
        # 2) Pinpoint + bridge
        bridge = _bridge_tokens_for_case_law(citations, refs, issue)
        if pin and bridge:
            base_tokens.append((pin + bridge)[:3])
        # 3) Anchors + bridge
        if anchors:
            base_tokens.append((anchors[:2] + bridge)[:3])
        # 4) Refs + bridge
        if refs:
            base_tokens.append((refs[:2] + bridge)[:3])
        # 5) Keyphrases from issue
        key_terms = []
        try:
            txt = (issue or "").lower()
            for kw in ["klima", "restbudget", "generation", "intertemporale", "freiheit", "pfad", "co2", "haushalt", "pflicht"]:
                if kw in txt:
                    key_terms.append(kw)
        except Exception:
            pass
        if key_terms:
            base_tokens.append((key_terms[:2] + bridge)[:3])
        # Deduplicate token sets and expand to queries (per finding only)
        query_set: List[str] = []
        for toks in base_tokens:
            q = " ".join(toks).strip()
            if q and q not in query_set:
                query_set.append(q)
        # If still too few, add fallbacks
        if not query_set and (refs or citations or anchors):
            query_set = [" ".join((citations or anchors or refs)[:2]).strip()]
        # As a last resort, synthesize from issue text for gaps / low-evidence items to avoid eligible=0
        if not query_set and issue:
            # use a compact tokenization: pick up to two salient terms (letters/numbers, length>=3)
            toks = [t for t in re.findall(r"[A-Za-zÄÖÜäöüß0-9]{3,}", issue)][:2]
            if toks:
                query_set = [" ".join(toks)]
        # Ensure minimum query budget per finding by creating lightweight variants
        # Prefer adding case-law bridge tokens or generic RN cues to reach the budget
        while len(query_set) < min_queries_per_finding:
            variant = None
            if bridge:
                # rotate bridge tokens to form slight variations
                idx = len(query_set) % len(bridge)
                base = (pin or anchors or refs or key_terms or [issue])
                base_tok = base[0] if base else ""
                variant = " ".join([base_tok, bridge[idx]]).strip()
            else:
                # fallback generic RN/ECLI hints
                variant = (query_set[0] + " Rn.") if query_set else (issue + " Rn.")
            if variant and variant not in query_set:
                query_set.append(variant)
            else:
                break
        # Cap per finding
        if len(query_set) > max_queries_per_finding:
            query_set = query_set[:max_queries_per_finding]
        # Count eligibility
        if query_set:
            eligible_findings += 1
        for query in query_set:
            if not query:
                continue
            items.append({
                "query": query,
                "refs": refs,
                "citations": (citations or anchors),
                "issue": issue,
                "severity": _map_severity(d),
                "hierarchy": _infer_hierarchy_from_refs(refs, d)
            })
    return {"items": items, "eligible_findings": eligible_findings, "total_findings": total_findings, "total_queries": len(items)}


def run_lcgs_evaluation_content_only(preds_findings: List[Any], csv_path: str,
                                     pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
    """Evaluate predictions against gold PDF content only.

    Steps:
    - Load gold PDF text, ensure FAISS index.
    - For each prediction, query gold FAISS with citations/refs; mark match if any section retrieved.
    - Build synthetic gold findings from matched sections (type=collision/gap inferred from preds).
    - Compute LCGS between preds and synthetic gold.
    """
    # Determinism
    random.seed(42)
    np.random.seed(42)

    # Build lightweight gold index and FAISS for dual check (auto-detect PDF/MD/TXT)
    from mas_legislative.tools.gold_index import load_gold_index, find_matches
    gold_idx = load_gold_index(gold_pdf_path)
    _ensure_gold_faiss(gold_idx["text"], gold_pdf_path)

    checks_pack = _pred_findings_to_section_checks(preds_findings, gold_idx)
    checks = checks_pack["items"]

    # Anchor-first direct match scoring
    confirmed = 0
    total = 0
    for it in checks:
        q = it["query"]
        if not q:
            continue
        total += 1
        # try hybrid (dense+sparse) and heuristic matches
        res_hybrid = _search_gold_sections(q, top_k=12) or []
        res_para = find_matches(gold_idx, q, max_hits=5)
        matched = False
        # Pinpoint requirement: explicit token in query (ECLI/Rn/§/Art.+Abs.)
        ql = q.lower()
        has_pinpoint = bool(re.search(r"ecli:|\brn\.?|rdnr|randnummer|§\s*\d+|art\.?\s*\d+", ql))
        # Accept match if any randnummer/article/paragraph with sufficient score or anchor substring
        for r in res_hybrid:
            ctype = r.get("chunk_type") or (r.get("metadata", {}) or {}).get("chunk_type", "")
            score = float(r.get("normalized_score", r.get("similarity_score", 0.0)) or 0.0)
            content_l = (r.get("content", "").lower())
            # Tightened acceptance: require pinpoint AND score threshold; optionally anchor corroboration
            score_ok = score >= (0.46 if ctype == "randnummer" else 0.52)
            anchor_hit = bool(q and ql in content_l)
            if has_pinpoint and score_ok and (ctype in ("randnummer", "article", "paragraph") or anchor_hit):
                matched = True
                break
        # Weight paragraph heuristic higher: if it finds a hit with bias tokens, treat as confirmed
        if not matched and res_para and has_pinpoint:
            matched = True
        if matched:
            confirmed += 1

    # Simple content match score (0–1); when no evaluable items, mark as not-evaluable but still compute bundle over preds
    if total == 0:
        result = {
            "LCGS": None,
            "LCGS_raw": None,
            "LCGS_note": "N/E (no evaluable items)",
            "submetrics": {"confirmed": confirmed, "total": total},
        }
    else:
        lcgs_score = (confirmed / total)
        result = {
            "LCGS": lcgs_score,
            "LCGS_raw": lcgs_score,
            "submetrics": {"confirmed": confirmed, "total": total},
        }

    # Fallback: if pinpoints/anchors failed to yield confirmations (or zero eligible),
    # compare report content vs. gold PDF content and use overlap as score.
    try:
        elig = checks_pack.get("eligible_findings", 0)
        need_fallback = (total == 0) or (confirmed == 0) or (elig == 0)
        if need_fallback and report_path and os.path.exists(report_path):
            # Load report text
            try:
                with open(report_path, "r", encoding="utf-8") as fr:
                    report_text = fr.read()
            except Exception:
                report_text = ""
            # Load gold text (already in gold_idx)
            gold_text = gold_idx.get("text", "")
            import re as _re
            def _norm_tokens(s: str) -> set:
                return set(_re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9§]+", (s or "").lower()))
            rep_set = _norm_tokens(report_text)
            gold_set = _norm_tokens(gold_text)
            overlap = 0.0
            if rep_set and gold_set:
                inter = len(rep_set & gold_set)
                union = len(rep_set | gold_set)
                overlap = float(inter) / float(union) if union else 0.0
            # Use overlap as LCGS in fallback mode
            result["LCGS"] = overlap
            result["LCGS_raw"] = overlap
            note = result.get("LCGS_note", "")
            fb_flag = f"fallback=content_overlap_used ({overlap:.4f})"
            result["LCGS_note"] = (note + " | " + fb_flag) if note else fb_flag
            # Expose in submetrics
            subs = result.get("submetrics", {}) or {}
            subs["fallback_used"] = 1
            subs["fallback_content_overlap"] = round(overlap, 4)
            result["submetrics"] = subs
    except Exception:
        # Non-fatal
        pass
    # Log minimal meta
    from datetime import datetime
    # Ensure ECLI present; try to parse from text if missing (MD content included)
    try:
        if not gold_idx.get("meta", {}).get("ecli"):
            m = re.search(r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+", gold_idx.get("text", ""))
            if m:
                gold_idx.setdefault("meta", {})["ecli"] = m.group(0)
    except Exception:
        pass

    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "pdf_path": pdf_path,
        "report_path": report_path,
        "gold_path": gold_pdf_path,
        "diagnostics": {
            "confirmed": confirmed,
            "preds": len(preds_findings),
            "gold_ecli": gold_idx.get("meta", {}).get("ecli", ""),
            "gold_case": gold_idx.get("meta", {}).get("case_numbers", ""),
            "eligible_findings": checks_pack.get("eligible_findings", 0),
            "total_findings": checks_pack.get("total_findings", 0),
            "total_queries": checks_pack.get("total_queries", 0),
        }
    }
    # Coverage annotation in note (eligible findings / total; queries)
    try:
        elig = checks_pack.get("eligible_findings", 0)
        totf = checks_pack.get("total_findings", 0)
        tq = checks_pack.get("total_queries", 0)
        note = result.get("LCGS_note", "")
        suffix = f"coverage: eligible={elig}/{totf}; queries={tq}"
        if (elig < 3) or (tq < 8):
            suffix = f"low {suffix}"
        result["LCGS_note"] = (f"{note} | {suffix}" if note else suffix)
    except Exception:
        pass
    # Attach bundle score (new) before CSV write
    try:
        bundle = _compute_bundle_score(preds_findings, result.get("LCGS"))
        result["bundle"] = bundle
    except Exception:
        pass
    append_result_to_csv(csv_path, result, meta)
    return result


def append_result_to_csv(csv_path: str, result: Dict[str, Any], meta: Dict[str, Any]) -> None:
    """Append evaluation result as a new row to csv (create with header if missing)."""
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    # Base fields (stable order)
    flat = {
        "timestamp": meta.get("timestamp"),
        "pdf_path": meta.get("pdf_path"),
        "report_path": meta.get("report_path"),
        "gold_path": meta.get("gold_path"),
        # Write numeric scores or empty when not-evaluable; add note separately
        "LCGS": ("" if result.get("LCGS") is None else result.get("LCGS")),
        "LCGS_raw": ("" if result.get("LCGS_raw") is None else result.get("LCGS_raw")),
        "LCGS_note": result.get("LCGS_note", ""),
        "SCOPE_penalty": result.get("SCOPE_penalty"),
        "HERR_penalty": result.get("HERR_penalty"),
        "RERR_penalty": result.get("RERR_penalty"),
    }
    sub = result.get("submetrics", {}) or {}
    for k, v in sub.items():
        flat[f"sub_{k}"] = v
    # diagnostics (optional): counts from meta
    if "diagnostics" in meta:
        for k, v in (meta.get("diagnostics") or {}).items():
            flat[f"diag_{k}"] = v
    # Log ablation flags and config/version hash if available
    conf = meta.get("config", {}) or {}
    ablation = meta.get("ablation", {}) or {}
    for k, v in ablation.items():
        flat[f"ablation_{k}"] = v
    if conf:
        # simple hash of key params for traceability
        s = json.dumps(conf, sort_keys=True)
        flat["config_hash"] = hashlib.sha256(s.encode("utf-8")).hexdigest()[:12]

    write_header = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
    # Inject HdR fields when present
    hdr_score = result.get("hdr_score")
    hdr_sub = result.get("hdr_sub", {}) or {}
    if hdr_score is not None:
        flat["hdr_score"] = hdr_score
        for k, v in hdr_sub.items():
            flat[f"hdr_sub_{k}"] = v

    # Stable header order: base keys first, then sub_*, hdr_sub_*, diag_*, ablation_*, and config_hash if present
    base_keys = [
        "timestamp","pdf_path","report_path","gold_path",
        "LCGS","LCGS_raw","LCGS_note",
        "SCOPE_penalty","HERR_penalty","RERR_penalty"
    ]
    sub_keys = sorted([k for k in flat.keys() if k.startswith("sub_")])
    hdr_keys = sorted([k for k in flat.keys() if k.startswith("hdr_sub_")])
    diag_keys = sorted([k for k in flat.keys() if k.startswith("diag_")])
    abl_keys = sorted([k for k in flat.keys() if k.startswith("ablation_")])
    tail_keys = [k for k in flat.keys() if k not in set(base_keys + sub_keys + hdr_keys + diag_keys + abl_keys)]
    fieldnames = base_keys + sub_keys + hdr_keys + diag_keys + abl_keys + tail_keys
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerow(flat)





def run_lcgs_evaluation_from_two_sets(preds_findings: List[Any], gold_findings: List[Any], csv_path: str,
                                      pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
    """Compute LCGS using two MAS finding sets (pred vs. gold/reference) and append to CSV."""
    # Freeze & Seeds: basic determinism
    random.seed(42)
    np.random.seed(42)
    # Collect diagnostics: validated vs. notes
    def _counts(lst):
        total = len(lst)
        notes = sum(1 for x in lst if ((getattr(x, "type", "") or _to_dict(x).get("type", "")).lower()=="note" or _to_dict(x).get("details", {}).get("policy_note")))
        return {"total": total, "notes": notes, "notes_ratio": (notes/total if total else 0.0)}

    diag = {
        "pred_total": _counts(preds_findings)["total"],
        "pred_notes": _counts(preds_findings)["notes"],
        "pred_notes_ratio": _counts(preds_findings)["notes_ratio"],
        "gold_total": _counts(gold_findings)["total"],
        "gold_notes": _counts(gold_findings)["notes"],
        "gold_notes_ratio": _counts(gold_findings)["notes_ratio"],
    }

    result = compute_lcgs_from_pred_and_gold_findings(preds_findings, gold_findings)
    # --- Extended metrics block (Evidence, Calibration, Doctrine/Hierarchy) ---
    ext = _compute_extended_metrics(preds_findings, gold_findings)
    # Merge extended submetrics into result
    subs = result.get("submetrics", {}) or {}
    subs.update(ext.get("submetrics", {}))
    result["submetrics"] = subs
    # Attach top-level extended fields if any
    for k in ("ECE", "reliability_bins_path"):
        if k in ext:
            result[k] = ext[k]

    from datetime import datetime
    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "pdf_path": pdf_path,
        "report_path": report_path,
        "gold_path": gold_pdf_path,
        # capture minimal config for versioning/traceability
        "config": {
            "PLANNER_MODEL": os.getenv("PLANNER_MODEL", "o3"),
            "AGENT_MODEL": os.getenv("AGENT_MODEL", "gpt-4o"),
            "TOP_K": os.getenv("TOP_K", "8"),
            "CONFIDENCE_LOW": os.getenv("CONFIDENCE_LOW", "0.6"),
            "CONFIDENCE_WARN": os.getenv("CONFIDENCE_WARN", "0.75"),
        },
        # ablation placeholders if caller provides
        "ablation": {
            "disable_evidence": os.getenv("ABLATE_EVIDENCE", "false"),
            "disable_hierarchy": os.getenv("ABLATE_HIERARCHY", "false"),
            "disable_web": os.getenv("ABLATE_WEB", "false"),
            "disable_faiss": os.getenv("ABLATE_FAISS", "false"),
        },
        "diagnostics": diag,
    }
    # If a baseline exists in CSV for the same doc pair without ablations, compute Δ vs. baseline
    try:
        delta = _compute_deltas_against_baseline(csv_path, pdf_path, gold_pdf_path, result, meta)
        if delta:
            # Flatten deltas into submetrics with prefix
            result["submetrics"].update({f"delta_{k}": v for k, v in delta.items()})
    except Exception:
        pass
    append_result_to_csv(csv_path, result, meta)
    return result


# ---------------------------------------------
# Extended evaluation helpers (new functionality)
# ---------------------------------------------

def _tokenize_citation(c: str) -> Dict[str, bool]:
    cl = str(c).lower()
    return {
        "has_page": bool(re.search(r"\bseite\s*\d+|p\.\s*\d+|s\.\s*\d+", cl)),
        "has_article": bool(re.search(r"art\.?\s*\d+", cl)),
        "has_paragraph": bool(re.search(r"§\s*\d+|abs\.?\s*\d+|\(\d+\)", cl)),
        "is_pinpoint": bool(re.search(r"ecli:|rn\.?|rdnr|randnummer|art\.?\s*\d+|§\s*\d+", cl)),
    }


def _extract_pred_gold_citations(preds: List[Any], golds: List[Any]) -> Dict[str, Any]:
    def _cits(lst):
        out = []
        for f in lst:
            d = _to_dict(f)
            c = []
            if isinstance(d.get("citations"), list):
                c.extend([str(x) for x in d["citations"]])
            det = d.get("details", {}) or {}
            if isinstance(det.get("citations"), list):
                c.extend([str(x) for x in det["citations"]])
            out.append(c)
        return out
    return {"pred": _cits(preds), "gold": _cits(golds)}


def _precision_recall_at_level(pred_cits: List[str], gold_cits: List[str], level: str) -> Dict[str, float]:
    def _filter(cs):
        def _match(tok):
            t = _tokenize_citation(tok)
            if level == "page":
                return t["has_page"]
            if level == "article":
                return t["has_article"]
            if level == "paragraph":
                return t["has_paragraph"]
            return False
        return [c for c in cs if _match(c)]

    p = _filter(pred_cits)
    g = set(_filter(gold_cits))
    if not p and not g:
        return {"P": 1.0, "R": 1.0, "F1": 1.0}
    if not p:
        return {"P": 0.0, "R": 0.0 if g else 1.0, "F1": 0.0}
    tp = sum(1 for c in p if c in g)
    P = tp / len(p) if p else 0.0
    R = tp / len(g) if g else 0.0
    F1 = (2 * P * R / (P + R)) if (P + R) else 0.0
    return {"P": P, "R": R, "F1": F1}


def _unsupported_claim_rate(preds: List[Any]) -> float:
    unsupported = 0
    total = 0
    for f in preds:
        d = _to_dict(f)
        total += 1
        cits = d.get("citations") or d.get("details", {}).get("citations") or []
        if not cits:
            unsupported += 1
    return (unsupported / total) if total else 0.0


def _pinpoint_accuracy(preds: List[Any]) -> float:
    total = 0
    pin = 0
    for f in preds:
        d = _to_dict(f)
        cits = (d.get("citations") or []) + (d.get("details", {}).get("citations") or [])
        if not cits:
            continue
        total += 1
        if any(_tokenize_citation(c)["is_pinpoint"] for c in cits):
            pin += 1
    return (pin / total) if total else 0.0


def _dual_evidence_pass_rate(preds: List[Any]) -> float:
    total = 0
    passed = 0
    for f in preds:
        d = _to_dict(f)
        det = d.get("details", {}) or {}
        ev = det.get("evidence_validation") if isinstance(det, dict) else None
        if isinstance(ev, dict):
            total += 1
            if bool(ev.get("passed")):
                passed += 1
    return (passed / total) if total else 0.0


def _canonical_compliance_rate(preds: List[Any]) -> float:
    official = {"eur-lex.europa.eu", "curia.europa.eu", "www.gesetze-im-internet.de", "www.bundesverfassungsgericht.de", "juris.bundesverfassungsgericht.de"}
    def _domain(u: str) -> str:
        try:
            from urllib.parse import urlparse
            return urlparse(u).netloc.lower()
        except Exception:
            return ""
    total = 0
    ok = 0
    for f in preds:
        d = _to_dict(f)
        det = d.get("details", {}) or {}
        canon = det.get("canonical_sources") or d.get("canonical_sources") or []
        if not isinstance(canon, list):
            continue
        if not canon:
            continue
        total += 1
        has_official = any(_domain(x.get("canonical_uri", "")) in official for x in canon if isinstance(x, dict))
        if has_official:
            ok += 1
    return (ok / total) if total else 0.0


def _has_case_without_ecli(preds: List[Any]) -> bool:
    import re
    pat_ecli = r"ECLI:[A-Z]{2}:[A-Za-z0-9]+:[0-9]{4}:[A-Za-z0-9_.:-]+"
    for f in preds:
        d = _to_dict(f)
        cits = (d.get("citations") or []) + (d.get("details", {}).get("citations") or [])
        if not cits:
            continue
        case_like = any(re.search(r"\b(BVerfG|BGH|BVerwG|EuGH|Urteil|Beschluss|Az\.)\b", str(c), flags=re.IGNORECASE) for c in cits)
        has_ecli = any(re.search(pat_ecli, str(c)) for c in cits)
        if case_like and not has_ecli:
            return True
    return False


def _consensus_score(preds: List[Any]) -> float:
    import re
    items = []
    for f in preds:
        d = _to_dict(f)
        issue = str(d.get("issue", ""))
        cits = [str(c) for c in (d.get("citations") or [])]
        toks = set(re.findall(r"(art\.?\s*\d+|§\s*\d+[a-z]*|ecli:[^\s]+|gg|aeuv|tfeu|nis2|richtlinie|vo\s*\(eu\))", (issue + " " + " ".join(cits)), flags=re.IGNORECASE))
        items.append(toks)
    n = len(items)
    if n <= 1:
        return 0.5
    scores = []
    for i in range(n):
        agree = 0
        total = 0
        for j in range(n):
            if i == j:
                continue
            total += 1
            if items[i] & items[j]:
                agree += 1
        scores.append(agree / total if total else 0.5)
    return float(sum(scores) / len(scores)) if scores else 0.5


def _compute_bundle_score(preds: List[Any], lcgs_value: float | None) -> Dict[str, Any]:
    # Submetrics
    lcgs_c = float(lcgs_value or 0.0)
    pin_rate = _pinpoint_accuracy(preds)
    dual_rate = _dual_evidence_pass_rate(preds)
    canon_rate = _canonical_compliance_rate(preds)
    consensus = _consensus_score(preds)
    # Weighted bundle
    score = 0.40 * lcgs_c + 0.20 * pin_rate + 0.20 * dual_rate + 0.10 * canon_rate + 0.10 * consensus
    # Hard gate violations
    hard_fail = _has_case_without_ecli(preds)
    # Decision thresholds
    min_part = min(pin_rate, dual_rate, canon_rate, consensus, lcgs_c)
    if hard_fail:
        decision = "fail"
    elif score >= 0.70 and min_part >= 0.55:
        decision = "pass"
    elif score >= 0.50:
        decision = "warn"
    else:
        decision = "fail"
    return {
        "score": round(float(score), 4),
        "decision": decision,
        "subs": {
            "bundle_lcgs_content": round(lcgs_c, 4),
            "bundle_pinpoint_rate": round(pin_rate, 4),
            "bundle_dual_evidence_rate": round(dual_rate, 4),
            "bundle_canonical_rate": round(canon_rate, 4),
            "bundle_consensus": round(consensus, 4),
            "bundle_hard_fail": hard_fail,
            "bundle_min_part": round(min_part, 4),
        },
    }


def _ece_from_confidences(preds: List[Any], num_bins: int = 10) -> Dict[str, Any]:
    # Use presence of citations as a weak correctness proxy for calibration
    bins = np.linspace(0.0, 1.0, num_bins + 1)
    bin_totals = np.zeros(num_bins)
    bin_correct = np.zeros(num_bins)
    bin_conf = np.zeros(num_bins)
    for f in preds:
        d = _to_dict(f)
        conf = float(d.get("confidence", 0.0))
        # correctness proxy: has pinpoint-style citation
        cits = (d.get("citations") or []) + (d.get("details", {}).get("citations") or [])
        correct = 1.0 if any(_tokenize_citation(c)["is_pinpoint"] for c in cits) else 0.0
        idx = min(num_bins - 1, max(0, np.digitize([conf], bins)[0] - 1))
        bin_totals[idx] += 1
        bin_correct[idx] += correct
        bin_conf[idx] += conf
    ece = 0.0
    reliability = []
    for i in range(num_bins):
        if bin_totals[i] == 0:
            reliability.append({"bin": i, "confidence": 0.0, "accuracy": 0.0, "count": 0})
            continue
        acc = bin_correct[i] / bin_totals[i]
        avg_conf = bin_conf[i] / bin_totals[i]
        ece += (bin_totals[i] / max(1, sum(bin_totals))) * abs(acc - avg_conf)
        reliability.append({"bin": i, "confidence": float(avg_conf), "accuracy": float(acc), "count": int(bin_totals[i])})
    # Save reliability curve JSON alongside CSV for visualization
    rel_path = os.path.join(os.path.dirname(PROJECT_ROOT), "reports", "reliability_curve.json")
    try:
        with open(rel_path, "w", encoding="utf-8") as f:
            json.dump(reliability, f, ensure_ascii=False, indent=2)
    except Exception:
        rel_path = ""
    return {"ECE": float(ece), "reliability": reliability, "reliability_bins_path": rel_path}


def _doctrine_hierarchy_accuracy(preds: List[Any], golds: List[Any]) -> Dict[str, float]:
    # Compare applicable_principles and inferred/explicit hierarchy labels
    def _prin(f):
        d = _to_dict(f)
        col = d.get("collision_data") or {}
        return set(col.get("applicable_principles") or [])

    def _hier(f):
        d = _to_dict(f)
        h = d.get("hierarchy") or _infer_hierarchy_from_refs(_extract_refs(d), d)
        return str(h or "")

    n = min(len(preds), len(golds))
    if n == 0:
        return {"principle_acc": 0.0, "hierarchy_acc": 0.0}
    prin_correct = 0
    hier_correct = 0
    for i in range(n):
        if _prin(preds[i]) == _prin(golds[i]):
            prin_correct += 1
        if _hier(preds[i]).lower() == _hier(golds[i]).lower():
            hier_correct += 1
    return {
        "principle_acc": prin_correct / n,
        "hierarchy_acc": hier_correct / n,
    }


def _compute_extended_metrics(preds_findings: List[Any], gold_findings: List[Any]) -> Dict[str, Any]:
    # Evidence metrics
    cg = _extract_pred_gold_citations(preds_findings, gold_findings)
    # concatenate gold citations as set per position; align by index for P/R
    levels = ["page", "article", "paragraph"]
    prf = {lvl: {"P": 0.0, "R": 0.0, "F1": 0.0} for lvl in levels}
    # Simple micro-averaging across aligned pairs
    n = min(len(cg["pred"]), len(cg["gold"]))
    for lvl in levels:
        P_sum = R_sum = F1_sum = 0.0
        for i in range(n):
            s = _precision_recall_at_level(cg["pred"][i], cg["gold"][i], lvl)
            P_sum += s["P"]; R_sum += s["R"]; F1_sum += s["F1"]
        if n:
            prf[lvl] = {"P": P_sum / n, "R": R_sum / n, "F1": F1_sum / n}

    unsupported_rate = _unsupported_claim_rate(preds_findings)
    pinpoint_acc = _pinpoint_accuracy(preds_findings)

    # Calibration
    cal = _ece_from_confidences(preds_findings)

    # Doctrine/Hierarchy
    dh = _doctrine_hierarchy_accuracy(preds_findings, gold_findings)

    sub = {
        "cit_P_page": prf["page"]["P"], "cit_R_page": prf["page"]["R"], "cit_F1_page": prf["page"]["F1"],
        "cit_P_article": prf["article"]["P"], "cit_R_article": prf["article"]["R"], "cit_F1_article": prf["article"]["F1"],
        "cit_P_paragraph": prf["paragraph"]["P"], "cit_R_paragraph": prf["paragraph"]["R"], "cit_F1_paragraph": prf["paragraph"]["F1"],
        "unsupported_claim_rate": unsupported_rate,
        "pinpoint_accuracy": pinpoint_acc,
        "principle_acc": dh["principle_acc"],
        "hierarchy_acc": dh["hierarchy_acc"],
    }
    return {"submetrics": sub, "ECE": cal.get("ECE", 0.0), "reliability_bins_path": cal.get("reliability_bins_path", "")}


def _compute_deltas_against_baseline(csv_path: str, pdf_path: str, gold_pdf_path: str, result: Dict[str, Any], meta: Dict[str, Any]) -> Dict[str, float]:
    """Compute deltas to the most recent baseline row (no ablations) for the same doc pair."""
    if not os.path.exists(csv_path):
        return {}
    try:
        rows = []
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for r in reader:
                if r.get("pdf_path") == pdf_path and r.get("gold_path") == gold_pdf_path and not any((r.get("ablation_disable_web") == "true", r.get("ablation_disable_faiss") == "true")):
                    rows.append(r)
        if not rows:
            return {}
        baseline = rows[-1]  # last occurrence
        deltas: Dict[str, float] = {}
        # Compare core and evidence metrics
        for k in ["LCGS", "sub_cit_P_page", "sub_cit_R_page", "sub_cit_F1_page",
                  "sub_cit_P_article", "sub_cit_R_article", "sub_cit_F1_article",
                  "sub_cit_P_paragraph", "sub_cit_R_paragraph", "sub_cit_F1_paragraph"]:
            cur = result.get("submetrics", {}).get(k.replace("sub_", "")) if k.startswith("sub_") else result.get(k)
            try:
                bas = float(baseline.get(k) or 0.0)
                if cur is not None:
                    deltas[k] = float(cur) - bas
            except Exception:
                continue
        return deltas
    except Exception:
        return {}


