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

    def log_agent(self, meta: Dict[str, Any]) -> None:
        self.log("agent_step", meta)

    def log_validation(self, meta: Dict[str, Any]) -> None:
        self.log("validate_step", meta)

    def log_decision(self, meta: Dict[str, Any]) -> None:
        self.log("decision", meta)


# Singleton-style accessor
telemetry = TelemetryManager()


