"""Lightweight Bayesian-like tuner harness (pseudo-BO) for agent hyperparameters.

Scope:
- Minimizes objective J = -RFI + λ·time + μ·cost (equivalently maximizes RFI − λ·time − μ·cost)
- Produces best-known parameter sets per agent and optional global context
- Stores results via ProceduralMemory for runtime application

This is intentionally simple (no external deps). It uses random search + best-neighbor sampling
as an approximation to BO for robustness and minimal footprint.
"""
from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List, Tuple

from mas_legislative.config import (
    BAYESIAN_TUNER_ENABLED,
    BO_MAX_TRIALS,
    BO_LAMBDA_TIME,
    BO_MU_COST,
)
from mas_legislative.tools.memory_store import get_memory


def _objective(rfi: float, runtime_s: float, cost: float) -> float:
    # Maximize RFI - λ·time - μ·cost
    return float(rfi) - (BO_LAMBDA_TIME * float(runtime_s)) - (BO_MU_COST * float(cost))


def _sample_space(agent_key: str) -> Dict[str, List[Any]]:
    # Define compact spaces per agent class of knobs (kept conservative)
    base = {
        "effort": ["low", "medium", "high"],
        "k_candidates": [1, 2, 3],
        "reflection_iters": [0, 1, 2, 3],
        "retrieval_top_k": [8, 12, 16, 24, 32],
        "hyde_alpha": [0.0, 0.3, 0.5, 0.7],
        "reranker_topn": [16, 32, 60, 80],
    }
    # Allow small specialization hooks later
    return base


def _evaluate_trial(agent_key: str, params: Dict[str, Any], run_fn) -> Tuple[float, Dict[str, Any]]:
    """Run a short evaluation pipeline using provided run_fn returning state.
    run_fn(agent_key, params) -> final_state dict with rfi_metrics and perf metadata.
    """
    t0 = time.time()
    try:
        state = run_fn(agent_key, params) or {}
    except Exception:
        state = {}
    dt = time.time() - t0
    rfi = 0.0
    cost = float((state.get("perf", {}) or {}).get("token_cost", 0.0)) if isinstance(state.get("perf", {}), dict) else 0.0
    try:
        rfi = float(((state.get("rfi_metrics", {}) or {}).get("RFI", 0.0)))
    except Exception:
        rfi = 0.0
    score = _objective(rfi, dt, cost)
    return score, {"rfi": rfi, "runtime": dt, "cost": cost, "state": state}


def tune_agent(agent_key: str, run_fn, trials: int = None) -> Dict[str, Any]:
    if int(BAYESIAN_TUNER_ENABLED or 0) == 0:
        return {"enabled": False}
    trials = trials or int(BO_MAX_TRIALS or 40)
    space = _sample_space(agent_key)
    keys = list(space.keys())
    best: Dict[str, Any] = {"score": float("-inf"), "params": {}, "metrics": {}}
    # Phase 1: random search
    for _ in range(max(1, trials // 2)):
        params = {k: random.choice(space[k]) for k in keys}
        # Apply knobs to env so retrieval/profile honors during run
        try:
            if "retrieval_top_k" in params:
                os.environ["TOP_K"] = str(params["retrieval_top_k"])  # Qdrant top_k fallback
            if "reranker_topn" in params:
                os.environ["RERANKER_TOPN"] = str(params["reranker_topn"])  # deeper rerank pool
            if "hyde_alpha" in params:
                os.environ["HYDE_BLEND_ALPHA"] = str(params["hyde_alpha"])  # HyDE blend weight
        except Exception:
            pass
        score, metrics = _evaluate_trial(agent_key, params, run_fn)
        if score > best["score"]:
            best = {"score": score, "params": params, "metrics": metrics}
    # Phase 2: local neighbor sampling
    for k in keys:
        vals = space[k]
        for v in vals:
            params = dict(best["params"]) if best["params"] else {kk: random.choice(space[kk]) for kk in keys}
            params[k] = v
            try:
                if "retrieval_top_k" in params:
                    os.environ["TOP_K"] = str(params["retrieval_top_k"])  # Qdrant top_k fallback
                if "reranker_topn" in params:
                    os.environ["RERANKER_TOPN"] = str(params["reranker_topn"])  # deeper rerank pool
                if "hyde_alpha" in params:
                    os.environ["HYDE_BLEND_ALPHA"] = str(params["hyde_alpha"])  # HyDE blend weight
            except Exception:
                pass
            score, metrics = _evaluate_trial(agent_key, params, run_fn)
            if score > best["score"]:
                best = {"score": score, "params": params, "metrics": metrics}

    # Persist best to ProceduralMemory
    try:
        mem = get_memory()
        key = f"policy/agent/{agent_key.upper()}"
        mem.procedural.set(key, best)
    except Exception:
        pass
    return best


