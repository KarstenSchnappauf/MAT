
# Saved copy of the core functions for reuse
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Tuple, Optional, Any
import json, csv, math, re, itertools, uuid
from collections import defaultdict, Counter

_word_re = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9§]+")

def norm_text(s: str) -> str:
    return " ".join(_word_re.findall((s or "").lower()))

def token_set(s: str) -> set:
    return set(norm_text(s).split())

def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0

def best_ref_similarity(refs_a: List[str], refs_b: List[str]) -> float:
    if not refs_a or not refs_b:
        return 0.0
    best = 0.0
    for ra in refs_a:
        ta = token_set(ra)
        for rb in refs_b:
            tb = token_set(rb)
            sim = jaccard(ta, tb)
            if sim > best:
                best = sim
                if best == 1.0:
                    return 1.0
    return best

def doctrine_similarity(doc_a: List[str], doc_b: List[str]) -> float:
    sa = set([norm_text(d) for d in (doc_a or []) if d])
    sb = set([norm_text(d) for d in (doc_b or []) if d])
    return jaccard(sa, sb)

SEVERITY_WEIGHT = {"critical": 3.0, "major": 2.0, "minor": 1.0}

@dataclass
class Finding:
    id: str
    type: str
    refs: List[str] = field(default_factory=list)
    doctrine: List[str] = field(default_factory=list)
    severity: str = "major"
    confidence: float = 0.8
    remedy: str = ""
    timeframe: str = ""
    citations: List[str] = field(default_factory=list)
    hierarchy: str = ""
    temporal_valid: Optional[bool] = None
    scope_penalty: int = 0
    meta: Dict[str, Any] = field(default_factory=dict)
    def norm_group(self) -> str:
        return "gap" if self.type in ("gap", "vagueness") else "collision"
    def sev_w(self) -> float:
        return SEVERITY_WEIGHT.get(self.severity, 2.0)

def type_compatible(t_pred: str, t_gold: str) -> bool:
    if t_pred == t_gold:
        return True
    if (t_pred in ("gap", "vagueness") and t_gold in ("gap", "vagueness")):
        return True
    return False

def build_candidates(preds: List[Finding], golds: List[Finding],
                     ref_threshold: float = 0.7,
                     doctrine_threshold: float = 0.5,
                     alpha: float = 0.6):
    cands = []
    for i, p in enumerate(preds):
        for j, g in enumerate(golds):
            if not type_compatible(p.type, g.type):
                continue
            ref_sim = best_ref_similarity(p.refs, g.refs)
            doc_sim = doctrine_similarity(p.doctrine, g.doctrine)
            if ref_sim >= ref_threshold or doc_sim >= doctrine_threshold:
                score = alpha * ref_sim + (1.0 - alpha) * doc_sim
                cands.append((i, j, score, ref_sim, doc_sim))
    cands.sort(key=lambda x: x[2], reverse=True)
    return cands

def greedy_match(preds: List[Finding], golds: List[Finding], cands):
    used_pred, used_gold = set(), set()
    match, sims = {}, {}
    for i, j, score, ref_sim, doc_sim in cands:
        if i in used_pred or j in used_gold:
            continue
        used_pred.add(i); used_gold.add(j)
        match[i] = j
        sims[i] = (score, ref_sim, doc_sim)
    return match, sims

def weighted_counts(items: List[Finding]) -> float:
    return sum(x.sev_w() for x in items)

def s_precision(tp_gold: List[Finding], fp_preds: List[Finding]) -> float:
    tp = weighted_counts(tp_gold)
    fp = weighted_counts(fp_preds)
    return (tp / (tp + fp)) if (tp + fp) > 0 else 0.0

def s_recall(tp_gold: List[Finding], fn_gold: List[Finding]) -> float:
    tp = weighted_counts(tp_gold)
    fn = weighted_counts(fn_gold)
    return (tp / (tp + fn)) if (tp + fn) > 0 else 0.0

def f1(p: float, r: float) -> float:
    return (2*p*r/(p+r)) if (p + r) > 0 else 0.0

def proportion_true(values: List[bool]) -> float:
    if not values:
        return 0.0
    return sum(1 for v in values if v) / len(values)

def remedy_compatible(pred: str, gold: str) -> bool:
    pred = (pred or "").strip().lower()
    gold = (gold or "").strip().lower()
    if not pred or not gold:
        return True
    if pred == gold:
        return True
    soft = {"amend", "narrow-interpret"}
    if pred in soft and gold in soft:
        return True
    return False

def temporal_match(pred: Finding, gold: Finding) -> bool:
    if pred.temporal_valid is not None:
        return bool(pred.temporal_valid)
    def norm(s): return " ".join(re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9§]+", (s or "").lower()))
    return norm(pred.timeframe) == norm(gold.timeframe) and pred.timeframe != ""

def compute_lcgs(preds: List[Finding], golds: List[Finding],
                 ref_threshold: float = 0.7,
                 doctrine_threshold: float = 0.5,
                 alpha: float = 0.6,
                 penalty_herr: int = 5,
                 penalty_rerr: int = 3):
    cands = build_candidates(preds, golds, ref_threshold, doctrine_threshold, alpha)
    match, sims = greedy_match(preds, golds, cands)
    groups = {"collision": {}, "gap": {}}
    for grp in groups.keys():
        tp_pairs = [(pi, gi) for pi, gi in match.items()
                    if preds[pi].norm_group() == grp and type_compatible(preds[pi].type, golds[gi].type)]
        tp_gold = [golds[gi] for pi, gi in tp_pairs]
        tp_pred = [preds[pi] for pi, gi in tp_pairs]
        fp_idx = [i for i, p in enumerate(preds) if p.norm_group() == grp and i not in match]
        fp_preds = [preds[i] for i in fp_idx]
        matched_gold = set(match.values())
        fn_idx = [j for j, g in enumerate(golds) if (g.type in (grp, "vagueness")) and j not in matched_gold]
        fn_gold = [golds[j] for j in fn_idx]
        groups[grp] = {"tp_pairs": tp_pairs, "tp_gold": tp_gold, "tp_pred": tp_pred,
                       "fp_preds": fp_preds, "fn_gold": fn_gold}
    sP_col = s_precision(groups["collision"]["tp_gold"], groups["collision"]["fp_preds"])
    sR_col = s_recall(groups["collision"]["tp_gold"], groups["collision"]["fn_gold"])
    sF1_col = (2*sP_col*sR_col/(sP_col+sR_col)) if (sP_col + sR_col) > 0 else 0.0
    sP_gap = s_precision(groups["gap"]["tp_gold"], groups["gap"]["fp_preds"])
    sR_gap = s_recall(groups["gap"]["tp_gold"], groups["gap"]["fn_gold"])
    sF1_gap = (2*sP_gap*sR_gap/(sP_gap+sR_gap)) if (sP_gap + sR_gap) > 0 else 0.0
    tp_pairs_all = groups["collision"]["tp_pairs"] + groups["gap"]["tp_pairs"]
    hc_flags, da_flags, tr_flags, tv_flags = [], [], [], []
    herr_count, rerr_count = 0, 0
    for pi, gi in tp_pairs_all:
        p, g = preds[pi], golds[gi]
        hc_ok = (not g.hierarchy) or (p.hierarchy == g.hierarchy)
        hc_flags.append(hc_ok)
        if not hc_ok:
            herr_count += 1
        doc_ok = doctrine_similarity(p.doctrine, g.doctrine) >= 0.5
        rem_ok = remedy_compatible(p.remedy, g.remedy)
        da_ok = doc_ok and rem_ok
        da_flags.append(da_ok)
        if doc_ok and not rem_ok:
            rerr_count += 1
        tr_flags.append(len(p.citations) > 0)
        tv_flags.append(temporal_match(p, g))
    HC = (sum(hc_flags)/len(hc_flags)) if hc_flags else 0.0
    DA = (sum(da_flags)/len(da_flags)) if da_flags else 0.0
    TR = (sum(tr_flags)/len(tr_flags)) if tr_flags else 0.0
    TV = (sum(tv_flags)/len(tv_flags)) if tv_flags else 0.0
    matched_pred_idx = set(match.keys())
    y_true, y_prob = [], []
    for i, p in enumerate(preds):
        y_true.append(1 if i in matched_pred_idx else 0)
        y_prob.append(min(max(p.confidence, 0.0), 1.0))
    if y_true:
        brier = sum((prob - y)**2 for prob, y in zip(y_prob, y_true)) / len(y_true)
        CAL = max(0.0, 1.0 - brier)
    else:
        CAL = 0.0
    SCOPE = sum(max(0, min(15, int(getattr(p, "scope_penalty", 0)))) for p in preds)
    HERR = herr_count * penalty_herr
    RERR = rerr_count * penalty_rerr
    Detection = 0.3 * sF1_col + 0.3 * sF1_gap
    Doctrine = 0.1 * HC + 0.1 * DA
    Evidence = 0.05 * TR + 0.05 * TV + 0.10 * CAL
    LCGS_raw = 100.0 * (Detection + Doctrine + Evidence)
    LCGS = max(0.0, min(100.0, LCGS_raw - SCOPE - HERR - RERR))
    result = {
        "LCGS": round(LCGS, 2),
        "LCGS_raw": round(LCGS_raw, 2),
        "SCOPE_penalty": SCOPE,
        "HERR_penalty": HERR,
        "RERR_penalty": RERR,
        "submetrics": {
            "sP_collision": round(sP_col, 3), "sR_collision": round(sR_col, 3), "sF1_collision": round(sF1_col, 3),
            "sP_gap": round(sP_gap, 3), "sR_gap": round(sR_gap, 3), "sF1_gap": round(sF1_gap, 3),
            "HC": round(HC, 3), "DA": round(DA, 3), "TR": round(TR, 3), "TV": round(TV, 3), "CAL": round(CAL, 3),
        },
    }
    return result
