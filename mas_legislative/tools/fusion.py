from __future__ import annotations

from typing import Dict, List


def reciprocal_rank_fusion(score_maps: List[Dict[str, float]], *, k: float = 60.0) -> Dict[str, float]:
    """RRF over ranked score maps. If scores are provided, we derive ranks from descending scores.
    Returns fused scores per doc_id.
    """
    ranks: List[List[str]] = []
    for sm in score_maps:
        # sort by score descending
        ranked = sorted(sm.items(), key=lambda kv: kv[1], reverse=True)
        ranks.append([doc_id for doc_id, _ in ranked])
    fusion: Dict[str, float] = {}
    for r in ranks:
        for idx, doc_id in enumerate(r):
            fusion[doc_id] = float(fusion.get(doc_id, 0.0) + 1.0 / (k + (idx + 1)))
    return fusion


def weighted_sum(score_maps: List[Dict[str, float]], weights: List[float]) -> Dict[str, float]:
    assert len(score_maps) == len(weights)
    fused: Dict[str, float] = {}
    # normalize weights
    s = float(sum(weights) or 1.0)
    ws = [float(w) / s for w in weights]
    keys = set()
    for sm in score_maps:
        keys.update(sm.keys())
    for k in keys:
        fused[k] = 0.0
        for sm, w in zip(score_maps, ws):
            fused[k] += float(sm.get(k, 0.0)) * float(w)
    return fused


def normalize(scores: Dict[str, float]) -> Dict[str, float]:
    if not scores:
        return {}
    vals = list(scores.values())
    lo, hi = float(min(vals)), float(max(vals))
    if hi <= lo + 1e-9:
        return {k: 0.0 for k in scores.keys()}
    return {k: float((v - lo) / (hi - lo)) for k, v in scores.items()}


__all__ = [
    "reciprocal_rank_fusion",
    "weighted_sum",
    "normalize",
]


