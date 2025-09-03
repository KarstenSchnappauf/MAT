import os
import csv
import re
from typing import Any, Dict, List, Tuple

OFFICIAL_DOMAINS = {
    "gesetze-im-internet.de",
    "eur-lex.europa.eu",
    "curia.europa.eu",
    "bverfg.de",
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
    vf: List[Dict[str, Any]] = state.get("validated_findings") or state.get("findings") or []
    audit_retrieval: List[Dict[str, Any]] = state.get("audit_retrieval") or []

    # 1) PAC: PDF Anchor Coverage — share of findings with any pdf_section_matches
    pac_n = 0
    for f in vf:
        det = (f.get("details") or {}) if isinstance(f, dict) else {}
        psm = det.get("pdf_section_matches") or {}
        sims = psm.get("similarities") or []
        if isinstance(sims, list) and len(sims) > 0:
            pac_n += 1
    PAC = (pac_n / max(1, len(vf))) if vf else 0.0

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

    # 3) LMR: Law-hint/ECLI/CELEX Match Rate — share of findings with pinpoint-like citations
    lmr_n = 0
    for f in vf:
        cits = []
        if isinstance(f, dict):
            cits = [str(c) for c in (f.get("citations") or [])]
        if any(_is_pinpoint_token(c) for c in cits):
            lmr_n += 1
    LMR = (lmr_n / max(1, len(vf))) if vf else 0.0

    # 4) CRR: Canonical Resolution Rate — share of findings with canonical official URL
    crr_n = 0
    for f in vf:
        canon = []
        if isinstance(f, dict):
            canon = f.get("canonical_sources") or []
        ok = False
        for row in canon:
            d = _domain(row.get("canonical_uri", ""))
            if d in OFFICIAL_DOMAINS:
                ok = True
                break
        if ok:
            crr_n += 1
    CRR = (crr_n / max(1, len(vf))) if vf else 0.0

    # 5) DEA: Dual‑Evidence Availability — share of findings with quote window + url
    dea_n = 0
    for f in vf:
        det = (f.get("details") or {}) if isinstance(f, dict) else {}
        nev = det.get("norm_evidence") or {}
        ok = False
        if isinstance(nev, dict) and nev:
            for _tok, ev in nev.items():
                if isinstance(ev, dict) and ev.get("target") and ev.get("url"):
                    ok = True
                    break
        if not ok:
            es = det.get("evidence_snippet") or {}
            if isinstance(es, dict) and es.get("target") and det.get("evidence_url"):
                ok = True
        if ok:
            dea_n += 1
    DEA = (dea_n / max(1, len(vf))) if vf else 0.0

    # 6) TAS: Tavily Authority Score — share of findings with any authoritative web result
    tas_n = 0
    for f in vf:
        wr = []
        if isinstance(f, dict):
            wr = f.get("web_research_results") or []
        ok = False
        for it in wr:
            d = _domain(it.get("url", ""))
            if d in OFFICIAL_DOMAINS:
                ok = True
                break
        if ok:
            tas_n += 1
    TAS = (tas_n / max(1, len(vf))) if vf else 0.0

    # 7) HY: HyDE Yield — unknown without explicit flags; approximate 0 if absent
    HY = 0.0
    try:
        hyde_flag = os.getenv("ENABLE_HYDE", "0")
        HY = 0.0 if str(hyde_flag) not in ("1", "true", "True") else 0.0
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
    header = [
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
    ]
    row = [
        meta.get("timestamp", ""),
        meta.get("pdf_path", ""),
        meta.get("report_path", ""),
        metrics.get("PAC", 0.0),
        metrics.get("HMQ", 0.0),
        metrics.get("LMR", 0.0),
        metrics.get("CRR", 0.0),
        metrics.get("DEA", 0.0),
        metrics.get("TAS", 0.0),
        metrics.get("HY", 0.0),
        metrics.get("RR", 0.0),
        metrics.get("RFI", 0.0),
    ]
    write_header = not os.path.exists(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow(header)
        w.writerow(row)


