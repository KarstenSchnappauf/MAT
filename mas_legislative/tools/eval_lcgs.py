import os
import csv
import json
import importlib.util
from typing import List, Dict, Any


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
    if isinstance(details.get("citations"), list):
        cits.extend([str(c) for c in details["citations"]])
    for wr in mas_finding.get("web_research_results", []) or []:
        if isinstance(wr, dict) and wr.get("citation"):
            cits.append(str(wr["citation"]))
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
        refs = _extract_refs(f_dict)
        doctrine = _extract_doctrine(f_dict)
        severity = _map_severity(f_dict)
        f_type = _infer_type(f_dict)
        remedy = _extract_remedy(f_dict)
        citations = _extract_citations(f_dict, refs)
        hierarchy = _infer_hierarchy_from_refs(refs, f_dict)
        confidence = float(f_dict.get("confidence", 0.0))

        # Optional fields
        timeframe = str(f_dict.get("details", {}).get("timeframe", ""))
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


def load_gold_findings(path: str) -> List[Any]:
    """Load gold findings JSON and convert to lcgs.Finding dataclasses."""
    lcgs = _load_lcgs_module()
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError("Gold file must be a JSON array of findings")
    results: List[Any] = []
    for i, g in enumerate(data):
        if not isinstance(g, dict):
            continue
        # Filter to lcgs.Finding fields
        allowed = {
            "id", "type", "refs", "doctrine", "severity", "confidence", "remedy",
            "timeframe", "citations", "hierarchy", "temporal_valid", "scope_penalty", "meta"
        }
        g_filtered = {k: v for k, v in g.items() if k in allowed}
        # Defaults
        g_filtered.setdefault("id", f"G{i+1}")
        g_filtered.setdefault("refs", [])
        g_filtered.setdefault("doctrine", [])
        g_filtered.setdefault("citations", [])
        g_filtered.setdefault("confidence", 0.9)
        g_filtered.setdefault("meta", {})
        results.append(lcgs.Finding(**g_filtered))
    return results


def compute_lcgs_from_findings(preds: List[Any], golds: List[Any]) -> Dict[str, Any]:
    lcgs = _load_lcgs_module()
    return lcgs.compute_lcgs(preds, golds)


def compute_lcgs_from_pred_and_gold_findings(preds_findings: List[Any], gold_findings: List[Any]) -> Dict[str, Any]:
    """Compute LCGS when both predictions and gold are MAS findings (objects/dicts)."""
    preds = convert_mas_findings_to_lcgs(preds_findings)
    golds = convert_mas_findings_to_lcgs(gold_findings)
    return compute_lcgs_from_findings(preds, golds)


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

    write_header = not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0
    fieldnames = list(flat.keys())
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        writer.writerow(flat)


def run_lcgs_evaluation(final_findings: List[Any], gold_path: str, csv_path: str, pdf_path: str, report_path: str) -> Dict[str, Any]:
    preds = convert_mas_findings_to_lcgs(final_findings)
    golds = load_gold_findings(gold_path)
    result = compute_lcgs_from_findings(preds, golds)

    from datetime import datetime
    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "pdf_path": pdf_path,
        "report_path": report_path,
        "gold_path": gold_path,
    }
    append_result_to_csv(csv_path, result, meta)
    return result


def run_lcgs_evaluation_from_two_sets(preds_findings: List[Any], gold_findings: List[Any], csv_path: str,
                                      pdf_path: str, report_path: str, gold_pdf_path: str) -> Dict[str, Any]:
    """Compute LCGS using two MAS finding sets (pred vs. gold/reference) and append to CSV."""
    result = compute_lcgs_from_pred_and_gold_findings(preds_findings, gold_findings)
    from datetime import datetime
    meta = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "pdf_path": pdf_path,
        "report_path": report_path,
        "gold_path": gold_pdf_path,
    }
    append_result_to_csv(csv_path, result, meta)
    return result


