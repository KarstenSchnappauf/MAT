import os
import json
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from mas_legislative.config import TELEMETRY_ENABLED, TELEMETRY_LEVEL, TELEMETRY_PATH


class TelemetryManager:
    """Lightweight telemetry/event sink writing JSONL lines to a dedicated folder.

    - Respects TELEMETRY_ENABLED and TELEMETRY_LEVEL from config
    - Creates one JSONL per run (run_id), plus an optional compact CSV for aggregates
    - Best-effort: never raises; IO errors are swallowed
    """

    def __init__(self) -> None:
        self.enabled = bool(int(TELEMETRY_ENABLED)) if isinstance(TELEMETRY_ENABLED, int) else bool(TELEMETRY_ENABLED)
        self.level = (TELEMETRY_LEVEL or "light").lower()
        self.base_path = TELEMETRY_PATH or "./reports/telemetry"
        self.run_id: str = uuid.uuid4().hex[:12]
        self._prepared: bool = False

    def _prepare(self) -> None:
        if self._prepared:
            return
        try:
            os.makedirs(self.base_path, exist_ok=True)
            self._prepared = True
        except Exception:
            self._prepared = False

    def file_path(self) -> str:
        day = datetime.now().strftime("%Y%m%d")
        return os.path.join(self.base_path, f"telemetry_{day}_{self.run_id}.jsonl")

    def log(self, event_type: str, payload: Dict[str, Any]) -> None:
        if not self.enabled:
            return
        self._prepare()
        event = {
            "type": event_type,
            "run_id": self.run_id,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            **payload,
        }
        try:
            with open(self.file_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False))
                f.write("\n")
        except Exception:
            # Never raise from observability
            pass

    # Convenience wrappers
    def log_run_start(self, meta: Dict[str, Any]) -> None:
        self.log("run_start", meta)

    def log_run_end(self, meta: Dict[str, Any]) -> None:
        self.log("run_end", meta)

    def log_retrieval(self, meta: Dict[str, Any]) -> None:
        self.log("retrieval_step", meta)

    def log_retrieval_policy(self, *, agent: str, allowed_cols: list[str], effective_cols: list[str], policy_weights: Dict[str, Any]) -> None:
        self.log("retrieval_policy", {
            "agent": agent,
            "allowed_cols": allowed_cols,
            "effective_cols": effective_cols,
            "policy_weights": policy_weights,
        })

    # Stage 3: Specific retrieval diagnostics helpers
    def log_retrieval_diagnostics(self, *, duplicate_embeddings_count: int = 0, reason_for_skip: str = "", guidance_applied: Dict[str, Any] = None, sources: Dict[str, Any] = None) -> None:
        self.log("retrieval_diagnostics", {
            "duplicate_embeddings_count": int(duplicate_embeddings_count or 0),
            "reason_for_skip": str(reason_for_skip or ""),
            "guidance_applied": dict(guidance_applied or {}),
            "sources": dict(sources or {}),
        })

    def log_agent(self, meta: Dict[str, Any]) -> None:
        self.log("agent_step", meta)

    def log_validation(self, meta: Dict[str, Any]) -> None:
        self.log("validate_step", meta)

    def log_decision(self, meta: Dict[str, Any]) -> None:
        self.log("decision", meta)

    # New helpers for report structure quality
    def log_report_filtering(self, pre_count: int, post_checklist: int, post_dedup: int) -> None:
        self.log("report_filtering", {
            "pre_count": pre_count,
            "post_checklist": post_checklist,
            "post_dedup": post_dedup,
        })

    def log_section_fill_rates(self, section_nonempty: Dict[str, bool]) -> None:
        self.log("report_sections", section_nonempty)

    def log_llm_micro(self, *, kind: str, decision: Dict[str, Any]) -> None:
        """Record micro LLM decisions (kind, decision payload)."""
        payload = {"kind": kind, **(decision or {})}
        self.log("llm_micro", payload)

    # --- Collision-specific telemetry helpers ---
    def log_collision(self, meta: Dict[str, Any]) -> None:
        """Persist a single collision event.

        Expected fields (best-effort; optional):
        - agent: str
        - collision_type: str
        - severity: str
        - confidence: float
        - principles: List[str]
        - affected_norms: int
        - validated: bool  (False when logged from agent scratchpad; True after report validation)
        - trace_id: str    (optional clustering key)
        """
        self.log("collision_event", dict(meta or {}))

    def log_collision_summary(
        self,
        *,
        collision_count: int,
        hint_count: int,
        severity_counts: Dict[str, int] | None = None,
        type_counts: Dict[str, int] | None = None,
        extra: Dict[str, Any] | None = None,
    ) -> None:
        """Persist an aggregate view for the current run.

        This should be emitted once per run (typically in the report/validation phase).
        """
        payload: Dict[str, Any] = {
            "run_id": self.run_id,
            "collision_count": int(collision_count or 0),
            "hint_count": int(hint_count or 0),
            "severity_counts": dict(severity_counts or {}),
            "type_counts": dict(type_counts or {}),
        }
        if isinstance(extra, dict) and extra:
            payload.update(extra)
        self.log("collision_summary", payload)


# Singleton-style accessor
telemetry = TelemetryManager()


