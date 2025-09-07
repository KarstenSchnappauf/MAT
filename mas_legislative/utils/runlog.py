import os
from datetime import datetime
from typing import List, Optional

from mas_legislative.agents.base import (
    RunRecord,
    MetaInfo,
    AuditLogLevel,
)
from mas_legislative.config import OUTPUT_DIR, AGENT_MODEL, PLANNER_MODEL


def _env(key: str, default: str = "") -> str:
    val = os.getenv(key)
    return val if val is not None else default


def get_audit_log_level() -> AuditLogLevel:
    # Default to full to ensure RFI telemetry persists; allow env override
    lvl = _env("MAS_AUDIT_LOG_LEVEL", "full").strip().lower()
    if lvl not in {"none", "light", "full"}:
        lvl = "full"
    return AuditLogLevel(lvl)


def get_index_version() -> str:
    # Allow manual override; otherwise fallback to basic tag
    return _env("INDEX_VERSION", "bundesgesetze@local|eu_law@local")


def get_as_of_date() -> str:
    return _env("AS_OF_DATE", datetime.now().date().isoformat())


def build_meta_info(agents_enabled: List[str]) -> MetaInfo:
    backbone = f"planner:{PLANNER_MODEL}|agents:{AGENT_MODEL}"
    return MetaInfo(
        jurisdiction_set=["DE:bund", "EU:union"],
        index_version=get_index_version(),
        as_of_date=get_as_of_date(),
        backbone_model=backbone,
        agents_enabled=agents_enabled or [],
    )


def get_default_audit_path() -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    day = datetime.now().strftime("%Y%m%d")
    return os.path.join(OUTPUT_DIR, f"audit_{day}.jsonl")


def append_record(record: RunRecord, *, filepath: Optional[str] = None) -> str:
    """Append a JSONL line for the given record. Returns the file path used."""
    fp = filepath or get_default_audit_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    line = record.to_jsonl_line()
    with open(fp, "a", encoding="utf-8") as f:
        f.write(line)
        f.write("\n")
    return fp



def append_audit_event(event: dict, *, filepath: Optional[str] = None) -> str:
    """Append a generic audit event as JSONL to the audit file.

    This complements RunRecord lines with callback and provenance events.
    """
    fp = filepath or get_default_audit_path()
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    try:
        import json
        line = json.dumps(event, ensure_ascii=False)
    except Exception:
        # Best-effort fallback
        line = str(event)
    with open(fp, "a", encoding="utf-8") as f:
        f.write(line)
        f.write("\n")
    return fp

