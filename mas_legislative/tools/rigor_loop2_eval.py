import os
import sys
import argparse
from typing import List, Dict, Any, Tuple

# Ensure package root is on sys.path for local package imports
PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PKG_ROOT not in sys.path:
    sys.path.insert(0, PKG_ROOT)

from mas_legislative.graph.mas_graph_faiss import build_faiss_graph
from mas_legislative.utils.logger import logger


def _load_docs_from_list(list_path: str) -> List[str]:
    docs: List[str] = []
    with open(list_path, "r", encoding="utf-8") as f:
        for line in f:
            p = line.strip()
            if not p:
                continue
            if os.path.exists(p):
                docs.append(p)
    return docs


def _pinpoint_accuracy(findings: List[Any]) -> float:
    import re
    if not findings:
        return 0.0
    def _has_pinpoint(f: Any) -> bool:
        try:
            d = f if isinstance(f, dict) else (f.dict() if hasattr(f, 'dict') else {})
            cits = d.get('citations') or []
            if any(isinstance(c, str) and (('§' in c) or ('Art' in c) or ('ECLI:' in c)) for c in cits):
                return True
            det = d.get('details') or {}
            if isinstance(det, dict):
                anchors = det.get('anchors') or []
                if isinstance(anchors, list) and anchors:
                    return True
                psm = det.get('pdf_section_matches') or {}
                if isinstance(psm, dict):
                    for key in ('similarities', 'focus_areas'):
                        for it in (psm.get(key) or []):
                            if isinstance(it, dict) and (it.get('anchor') or it.get('page_id') is not None):
                                return True
        except Exception:
            return False
        return False
    ok = sum(1 for f in findings if _has_pinpoint(f))
    return ok / max(1, len(findings))


def _evidence_f1_paragraph_proxy(findings: List[Any]) -> float:
    # Proxy: P = share of matched sections carrying an anchor or page_id; R = share of findings with any matched section
    # F1 = harmonic mean. This is a proxy in absence of manual gold labels.
    if not findings:
        return 0.0
    matched_sections = 0
    matched_with_anchor_or_page = 0
    findings_with_match = 0
    for f in findings:
        try:
            d = f if isinstance(f, dict) else (f.dict() if hasattr(f, 'dict') else {})
            det = d.get('details') or {}
            psm = det.get('pdf_section_matches') or {}
            sims = []
            for key in ('similarities', 'focus_areas'):
                arr = psm.get(key) or []
                if isinstance(arr, list):
                    sims.extend(arr)
            if sims:
                findings_with_match += 1
                for it in sims:
                    if not isinstance(it, dict):
                        continue
                    matched_sections += 1
                    if (it.get('anchor') or it.get('page_id') is not None):
                        matched_with_anchor_or_page += 1
        except Exception:
            continue
    precision = (matched_with_anchor_or_page / matched_sections) if matched_sections else 0.0
    recall = (findings_with_match / max(1, len(findings)))
    return (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0


def _run_single(graph, pdf_path: str) -> Dict[str, Any]:
    state = {"pdf_path": pdf_path}
    try:
        final_state = graph.invoke(state)
        return final_state
    except Exception as e:
        logger.log_error("RIGOR_EVAL", e, {"pdf_path": pdf_path, "action": "graph_invoke"})
        return {"report_md": "", "findings": [], "validated_findings": []}


def run_experiment(docs: List[str], mode_name: str) -> Dict[str, float]:
    graph = build_faiss_graph()
    pinpoints: List[float] = []
    f1s: List[float] = []
    for pdf in docs:
        logger.log_agent_progress("RIGOR_EVAL", f"running_{mode_name}", pdf)
        st = _run_single(graph, pdf)
        vfs = st.get("validated_findings") or st.get("findings") or []
        pinpoints.append(_pinpoint_accuracy(vfs))
        f1s.append(_evidence_f1_paragraph_proxy(vfs))
    import statistics as stats
    return {
        f"pinpoint_mean_{mode_name}": float(stats.mean(pinpoints)) if pinpoints else 0.0,
        f"pinpoint_std_{mode_name}": float(stats.pstdev(pinpoints)) if len(pinpoints) > 1 else 0.0,
        f"evidence_f1_mean_{mode_name}": float(stats.mean(f1s)) if f1s else 0.0,
        f"evidence_f1_std_{mode_name}": float(stats.pstdev(f1s)) if len(f1s) > 1 else 0.0,
    }


def append_csv(csv_path: str, row: Dict[str, Any]) -> None:
    import csv
    header = list(row.keys())
    exists = os.path.exists(csv_path)
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header)
        if not exists:
            w.writeheader()
        w.writerow(row)


def main():
    ap = argparse.ArgumentParser(description="Rigor Loop 2 A/B evaluation (baseline vs improved)")
    ap.add_argument("--list", required=True, help="Path to a text file with absolute PDF paths (one per line)")
    ap.add_argument("--csv", default="/Users/karsten/MAT/reports/eval_results.csv", help="CSV output to append results")
    args = ap.parse_args()

    docs = _load_docs_from_list(args.list)
    if len(docs) < 1:
        print("No documents found in list; aborting.")
        sys.exit(2)

    # Baseline: disable overlay fix and column reconstruction
    os.environ["BASELINE_NO_OVERLAY_FIX"] = "1"
    os.environ["PDF_COLUMN_MODE"] = "off"
    res_base = run_experiment(docs, "baseline")

    # Improved: enable overlay fix and auto column reconstruction
    os.environ["BASELINE_NO_OVERLAY_FIX"] = "0"
    os.environ["PDF_COLUMN_MODE"] = "auto"
    res_impr = run_experiment(docs, "improved")

    delta_pinpoint = res_impr.get("pinpoint_mean_improved", 0.0) - res_base.get("pinpoint_mean_baseline", 0.0)
    delta_f1 = res_impr.get("evidence_f1_mean_improved", 0.0) - res_base.get("evidence_f1_mean_baseline", 0.0)

    row = {
        "n_docs": len(docs),
        **res_base,
        **res_impr,
        "delta_pinpoint": delta_pinpoint,
        "delta_evidence_f1": delta_f1,
    }
    append_csv(args.csv, row)
    print("A/B results appended to:", args.csv)
    print(row)


if __name__ == "__main__":
    main()


