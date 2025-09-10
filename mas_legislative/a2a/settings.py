import json
import os
from typing import Any, Dict


_RUNTIME_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "runtime_settings.json"))


_WHITELIST = {
    "ENABLE_REFLECTION": int,
    "EVAL_STRICT": int,
    "TOP_K": int,
    "PDF_MIN_NORM_SCORE": float,
    "MAX_CONTEXT_CHUNKS": int,
    "COV_MAX_RETRIES": int,
    "COV_MIN_IMPROVEMENT": float,
    "CONSENSUS_CONFIDENCE_BOOST": float,
    # Memory toggles (UI-managed)
    "ENABLE_MEMORY_SEMANTIC": int,
    "ENABLE_MEMORY_EPISODIC": int,
    "ENABLE_MEMORY_PROCEDURAL": int,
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


