from __future__ import annotations

from typing import Any, Dict, Optional

# Centralized, lightweight supervisor facade to expose config budgets (per run) to all modules.
# This mirrors the graph's _RetrievalSupervisor gating so that agents/tools can respect budgets
# without importing graph internals.

try:
    from mas_legislative.config import (
        RETRIEVAL_SUPERVISOR_ENABLED,
        get_supervisor_budget,
        get_supervisor_agent_overrides,
        BUDGET_AUTO_APPROVE,
    )
except Exception:  # Fallback defaults if config import fails early
    RETRIEVAL_SUPERVISOR_ENABLED = 1  # type: ignore
    def get_supervisor_budget() -> Dict[str, Any]:  # type: ignore
        return {"pdf_search_calls": 24, "qdrant_calls": 16, "deep_web_calls": 2, "stall_limit": 2}
    def get_supervisor_agent_overrides() -> Dict[str, Any]:  # type: ignore
        return {}
    BUDGET_AUTO_APPROVE = 0  # type: ignore

_state_ref: Optional[Dict[str, Any]] = None
_enabled: bool = bool(int(RETRIEVAL_SUPERVISOR_ENABLED)) if RETRIEVAL_SUPERVISOR_ENABLED is not None else True
_base_budget: Dict[str, Any] = dict(get_supervisor_budget())
_overrides: Dict[str, Any] = dict(get_supervisor_agent_overrides()) if isinstance(get_supervisor_agent_overrides(), dict) else {}

_counters: Dict[str, Dict[str, int]] = {}
_last_quality: Dict[str, float] = {}
_stalls: Dict[str, int] = {}
_extra: Dict[str, Dict[str, int]] = {}
_reasons: Dict[str, str] = {}


def set_state(state: Dict[str, Any]) -> None:
    """Attach the current graph state reference for quality/stall tracking.

    This should be called once per run by the graph layer.
    """
    global _state_ref
    _state_ref = state


def _budget_for(agent: str) -> Dict[str, Any]:
    b = dict(_base_budget)
    try:
        if isinstance(_overrides, dict) and agent in _overrides:
            for k, v in (_overrides.get(agent) or {}).items():
                b[k] = v
    except Exception:
        pass
    try:
        x = (_extra.get(agent) or {})
        for k, v in x.items():
            b[k] = int(b.get(k, 0)) + int(v or 0)
    except Exception:
        pass
    return b


def _quality() -> float:
    """Approximate run quality for stall detection (PAC/DEA mean)."""
    try:
        if not isinstance(_state_ref, dict):
            return 0.0
        rfi = (_state_ref.get("rfi_metrics") or {})
        if not rfi:
            from mas_legislative.tools.rfi_metrics import compute_rfi_from_state as _rfi
            rfi = _rfi(_state_ref) or {}
        pac = float(rfi.get("PAC", 0.0) or 0.0)
        dea = float(rfi.get("DEA", 0.0) or 0.0)
        return (pac + dea) / 2.0 if (pac or dea) else pac
    except Exception:
        return 0.0


def _record_progress(agent: str) -> None:
    try:
        cur = _quality()
        if agent not in _last_quality:
            _last_quality[agent] = cur
            _stalls[agent] = 0
            return
        if cur >= (_last_quality[agent] + 0.01):
            _stalls[agent] = 0
            _last_quality[agent] = cur
        else:
            _stalls[agent] = int(_stalls.get(agent, 0)) + 1
    except Exception:
        pass


def _allow(resource: str, agent: str) -> bool:
    if not _enabled:
        return True
    agent = (agent or "SYSTEM").upper()
    c = _counters.setdefault(agent, {"pdf_search_calls": 0, "qdrant_calls": 0, "deep_web_calls": 0})
    b = _budget_for(agent)
    used = int(c.get(resource, 0))
    limit = int(b.get(resource, 0))

    if used >= limit:
        try:
            if int(BUDGET_AUTO_APPROVE or 0) == 1:
                # Grant small extra allowance automatically
                inc = {"pdf_search_calls": 3, "qdrant_calls": 3, "deep_web_calls": 2}.get(resource, 1)
                _extra.setdefault(agent, {})[resource] = int(_extra.get(agent, {}).get(resource, 0)) + int(inc)
                b = _budget_for(agent)
                limit = int(b.get(resource, limit))
                # Emit a clear CLI log indicating which agent received auto-approved budget
                try:
                    from mas_legislative.utils.logger import logger as _lg
                    _lg.log_agent_progress("SUPERVISOR", "budget_auto_approved", f"agent={agent} resource={resource} +{inc}")
                except Exception:
                    pass
            else:
                # Emit a clear CLI log indicating which agent requested extra budget but prompting is disabled
                try:
                    from mas_legislative.utils.logger import logger as _lg
                    _lg.log_agent_progress("SUPERVISOR", "budget_request_blocked", f"agent={agent} resource={resource} (interactive disabled)")
                except Exception:
                    pass
                return False
        except Exception:
            return False

    # Stall guard
    try:
        stall_limit = int(b.get("stall_limit", 2))
        if int(_stalls.get(agent, 0)) >= stall_limit:
            return False
    except Exception:
        pass

    c[resource] = used + 1
    _record_progress(agent)
    try:
        _log_budget(agent)
    except Exception:
        pass
    return True


def allow_pdf(agent: str = "SYSTEM") -> bool:
    return _allow("pdf_search_calls", agent)


def allow_qdrant(agent: str = "SYSTEM") -> bool:
    return _allow("qdrant_calls", agent)


def allow_web(agent: str = "SYSTEM") -> bool:
    return _allow("deep_web_calls", agent)


def mark_progress(agent: str = "SYSTEM") -> None:
    _record_progress((agent or "SYSTEM").upper())


def snapshot(agent: str = "SYSTEM") -> Dict[str, Any]:
    agent = (agent or "SYSTEM").upper()
    c = _counters.get(agent, {"pdf_search_calls": 0, "qdrant_calls": 0, "deep_web_calls": 0})
    b = _budget_for(agent)
    def _row(key: str) -> Dict[str, int]:
        used = int(c.get(key, 0))
        lim = int(b.get(key, 0))
        return {"used": used, "limit": lim, "remaining": max(lim - used, 0)}
    stall_limit = int(b.get("stall_limit", 2))
    return {
        "pdf": _row("pdf_search_calls"),
        "qdrant": _row("qdrant_calls"),
        "web": _row("deep_web_calls"),
        "stalls": {"used": int(_stalls.get(agent, 0)), "limit": stall_limit},
        "last_reason": _reasons.get(agent, ""),
    }


def log_snapshot(agent: str = "SYSTEM") -> None:
    try:
        s = snapshot(agent)
        msg = (
            f"pdf {s['pdf']['remaining']}/{s['pdf']['limit']}, "
            f"qdrant {s['qdrant']['remaining']}/{s['qdrant']['limit']}, "
            f"web {s['web']['remaining']}/{s['web']['limit']} (stalls {s['stalls']['used']}/{s['stalls']['limit']})"
        )
        from mas_legislative.utils.logger import logger as _lg
        _lg.log_agent_progress((agent or 'SYSTEM').upper(), "budget", msg)
    except Exception:
        pass


def _log_budget(agent: str = "SYSTEM") -> None:
    # Internal helper: same as log_snapshot but used after mutations
    log_snapshot(agent)


def apply_guidance(guidance: Dict[str, Any], agent: str = "SYSTEM") -> None:
    """Apply judge/router guidance deterministically to budgets and behavior.

    Supported keys:
      - top_k_override (ignored here; used in retrieval layer)
      - max_retries → increase qdrant_calls proportionally within safe caps
      - require_pinpoint / require_canonical / require_dual_evidence (record reason)
    """
    try:
        agent = (agent or "SYSTEM").upper()
        g = guidance or {}
        # Increase qdrant_calls modestly based on max_retries (safe cap: +6)
        mr = int(g.get("max_retries", 0) or 0)
        if mr > 0:
            inc = min(6, 2 * mr)
            _extra.setdefault(agent, {})["qdrant_calls"] = int(_extra.get(agent, {}).get("qdrant_calls", 0)) + inc
        # Record reason flags for logging/diagnostics
        reasons = []
        for k in ("require_pinpoint", "require_canonical", "require_dual_evidence"):
            if bool(g.get(k)):
                reasons.append(k)
        if reasons:
            _reasons[agent] = ",".join(reasons)
        _log_budget(agent)
    except Exception:
        pass


def totals_all() -> Dict[str, int]:
    """Aggregate used counters across all agents for CSV/telemetry.

    Returns keys: pdf_search_calls, qdrant_calls, deep_web_calls (used counts).
    """
    try:
        totals: Dict[str, int] = {"pdf_search_calls": 0, "qdrant_calls": 0, "deep_web_calls": 0}
        for _agent, ctrs in (_counters or {}).items():
            try:
                totals["pdf_search_calls"] += int((ctrs or {}).get("pdf_search_calls", 0))
                totals["qdrant_calls"] += int((ctrs or {}).get("qdrant_calls", 0))
                totals["deep_web_calls"] += int((ctrs or {}).get("deep_web_calls", 0))
            except Exception:
                continue
        return totals
    except Exception:
        return {"pdf_search_calls": 0, "qdrant_calls": 0, "deep_web_calls": 0}


