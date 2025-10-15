import json
import os
from typing import Any, Dict


_RUNTIME_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "runtime_settings.json"))


_WHITELIST = {
    # Analysis
    "ENABLE_REFLECTION": int,
    "MAX_REFLECTION_ITERATIONS": int,
    "ENHANCED_REFLECTION": int,
    "REASONING_FORCE": int,
    
    # Retrieval
    "TOP_K": int,
    "ENABLE_RERANKER": int,
    "RERANKER_TOPN": int,
    "ENABLE_HYDE": int,
    "HYDE_BLEND_ALPHA": float,
    "ENABLE_DEEP_WEB": int,
    "ENABLE_SPLADE": int,
    "ENABLE_COLBERT": int,
    
    # Evidence
    "REQUIRE_PINPOINT_IN_QUERY": int,
    "REQUIRE_CANONICAL": int,
    "STRICT_DUAL_EVIDENCE": int,
    "REQUIRE_ECLI_RN": int,
    "CANONICAL_STRICT": int,
    "INTELLIGENT_ENFORCEMENT": int,
    "INTELLIGENT_CANONICALS": int,
    "INTELLIGENT_PINPOINTS": int,
    "INTELLIGENT_DUAL_EVIDENCE": int,
    
    # Budget
    "BUDGET_AUTO_APPROVE": int,
    "INTERACTIVE_BUDGET_PROMPT": int,
    "RETRIEVAL_SUPERVISOR_ENABLED": int,
    "SUPERVISOR_BUDGET_PDF_CALLS": int,
    "SUPERVISOR_BUDGET_QDRANT_CALLS": int,
    "SUPERVISOR_BUDGET_WEB_CALLS": int,
    
    # Memory
    "ENABLE_MEMORY_SEMANTIC": int,
    "ENABLE_MEMORY_EPISODIC": int,
    "ENABLE_MEMORY_PROCEDURAL": int,
    
    # Report
    "REPORT_MIN_CONFIDENCE": float,
    "REPORT_MIN_CRR": float,
    "REPORT_MIN_DEA": float,
    "REPORT_GATING_ENABLED": int,
    "REPORT_DOWNGRADE_ON_FAIL": int,
    "REPORT_DEDUP_ENABLED": int,
    
    # Advanced
    "TELEMETRY_ENABLED": int,
    "EARLY_EXIT_ENABLED": int,
    "EARLY_EXIT_RFI_TAU": float,
    "COV_MAX_RETRIES": int,
    "COV_MIN_IMPROVEMENT": float,
    "PDF_MIN_NORM_SCORE": float,
    "MAX_CONTEXT_CHUNKS": int,
    "CONSENSUS_CONFIDENCE_BOOST": float,
    "EVAL_STRICT": int,
}


def _load_runtime() -> Dict[str, Any]:
    if not os.path.exists(_RUNTIME_FILE):
        return {}
    try:
        with open(_RUNTIME_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_runtime(d: Dict[str, Any]) -> None:
    try:
        with open(_RUNTIME_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_settings() -> Dict[str, Any]:
    # Effective view: env overrides runtime; config.py is not mutated here
    eff: Dict[str, Any] = {}
    rt = _load_runtime()
    for k, typ in _WHITELIST.items():
        v = os.environ.get(k)
        if v is not None:
            try:
                eff[k] = typ(v)
                continue
            except Exception:
                eff[k] = v
                continue
        if k in rt:
            eff[k] = rt[k]
    return eff


def set_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(updates, dict):
        raise ValueError("updates must be a dict")
    rt = _load_runtime()
    for k, v in updates.items():
        if k not in _WHITELIST:
            continue
        typ = _WHITELIST[k]
        try:
            rt[k] = typ(v)
        except Exception:
            rt[k] = v
    _save_runtime(rt)
    return get_settings()


