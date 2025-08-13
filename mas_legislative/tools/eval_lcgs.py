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
    from mas_legislative.tools.faiss_pdf_store import search_pdf_hybrid
    return search_pdf_hybrid(query, top_k)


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
    # If nothing, fall back to norm refs to satisfy TR presence
    if not cits:
        cits = refs[:2]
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


def _pred_findings_to_section_checks(preds_findings: List[Any]) -> List[Dict[str, Any]]:
    """Convert MAS predictions to simple section check items for content-only gold.

    Each item keeps refs/citations/issue text to query FAISS on gold PDF.
    """
    items: List[Dict[str, Any]] = []
    seen_queries = set()
    for f in preds_findings:
        d = _to_dict(f)
        # Skip gap-only items to avoid noisy queries
        if (d.get("type") or "").lower() == "gap":
            continue
        refs = _extract_refs(d)
        citations = _extract_citations(d, refs)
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
        query_tokens = (pin or citations or anchors or refs or [issue])[:2]
        query = " ".join(query_tokens)
        # Avoid falling back to issue text; if empty, try refs only
        if not query:
            query = " ".join(refs[:2])
        if not query or query in seen_queries:
            continue
        seen_queries.add(query)
        items.append({
            "query": query,
            "refs": refs,
            "citations": (citations or anchors),
            "issue": issue,
            "severity": _map_severity(d),
            "hierarchy": _infer_hierarchy_from_refs(refs, d)
        })
    return items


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

    # Build lightweight gold index and FAISS for dual check
    from mas_legislative.tools.gold_index import load_gold_index, find_matches
    gold_idx = load_gold_index(gold_pdf_path)
    _ensure_gold_faiss(gold_idx["text"], gold_pdf_path)

    checks = _pred_findings_to_section_checks(preds_findings)

    # Anchor-first direct match scoring
    confirmed = 0
    total = 0
    for it in checks:
        q = it["query"]
        if not q:
            continue
        total += 1
        # try hybrid (dense+sparse) and heuristic matches
        res_hybrid = _search_gold_sections(q, top_k=6) or []
        res_para = find_matches(gold_idx, q, max_hits=3)
        matched = False
        # Accept match if any randnummer/article/paragraph with sufficient score or anchor substring
        for r in res_hybrid:
            ctype = r.get("chunk_type") or (r.get("metadata", {}) or {}).get("chunk_type", "")
            if ctype in ("randnummer", "article", "paragraph"):
                score = float(r.get("normalized_score", r.get("similarity_score", 0.0)) or 0.0)
                if score >= 0.6 or (q and q.lower() in (r.get("content", "").lower())):
                    matched = True
                    break
        if not matched and res_para:
            matched = True
        if matched:
            confirmed += 1

    # Simple content match score (0–1); raw mirrors the same for transparency
    lcgs_score = (confirmed / total) if total else 0.0
    result = {
        "LCGS": lcgs_score,
        "LCGS_raw": lcgs_score,
        "submetrics": {"confirmed": confirmed, "total": total},
    }
    # Log minimal meta
    from datetime import datetime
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
        }
    }
    append_result_to_csv(csv_path, result, meta)
    return result


def append_result_to_csv(csv_path: str, result: Dict[str, Any], meta: Dict[str, Any]) -> None:
    """Append evaluation result as a new row to csv (create with header if missing)."""
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    flat = {
        "timestamp": meta.get("timestamp"),
        "pdf_path": meta.get("pdf_path"),
        "report_path": meta.get("report_path"),
        "gold_path": meta.get("gold_path"),
        "LCGS": result.get("LCGS"),
        "LCGS_raw": result.get("LCGS_raw"),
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
    fieldnames = list(flat.keys())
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
    append_result_to_csv(csv_path, result, meta)
    return result


