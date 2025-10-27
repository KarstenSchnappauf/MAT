"""SQLite persistence for MAS Legislative analysis history."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from mas_legislative.tools.rfi_metrics import compute_rfi_from_state

# Maximum rows to keep to prevent unbounded growth
_MAX_ROWS = int(os.getenv("MAS_HISTORY_MAX_ROWS", "5000"))


@dataclass
class PersistedRun:
  task_id: str
  status: str
  pdf_path: Optional[str]
  prompt: Optional[str]
  mode: Optional[str]
  selected_agents: List[str]
  started_at: Optional[str]
  finished_at: Optional[str]
  duration_seconds: Optional[float]
  findings_count: int
  artifacts_count: int
  kpis: Dict[str, Any]
  rfi: Dict[str, Any]
  metadata: Dict[str, Any]


class HistoryStore:
  """Singleton wrapper around SQLite, optimized for history lookups."""

  _instance: Optional["HistoryStore"] = None

  def __init__(self, db_path: Path) -> None:
    self.db_path = db_path
    self.db_path.parent.mkdir(parents=True, exist_ok=True)
    self._init_db()

  @classmethod
  def instance(cls) -> "HistoryStore":
    if cls._instance is None:
      root = Path(os.getenv("MAS_HISTORY_DB", "/Users/karsten/MAT/reports/analysis_history.sqlite"))
      cls._instance = cls(root)
    return cls._instance

  @contextmanager
  def _conn(self):
    conn = sqlite3.connect(str(self.db_path))
    try:
      yield conn
      conn.commit()
    finally:
      conn.close()

  def _init_db(self) -> None:
    with self._conn() as conn:
      conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analyses (
          task_id TEXT PRIMARY KEY,
          status TEXT,
          pdf_path TEXT,
          prompt TEXT,
          mode TEXT,
          selected_agents TEXT,
          started_at TEXT,
          finished_at TEXT,
          duration_seconds REAL,
          findings_count INTEGER,
          artifacts_count INTEGER,
          kpis_json TEXT,
          rfi_json TEXT,
          metadata_json TEXT
        )
        """
      )

      conn.execute(
        """
        CREATE TABLE IF NOT EXISTS artifacts (
          task_id TEXT,
          artifact_id TEXT,
          path TEXT,
          PRIMARY KEY (task_id, artifact_id)
        )
        """
      )

      conn.execute(
        """
        CREATE TABLE IF NOT EXISTS warnings (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id TEXT,
          title TEXT,
          message TEXT,
          category TEXT,
          created_at TEXT
        )
        """
      )

  def record_run(self, *, task_id: str, state: Any, params: Dict[str, Any], kpis: Dict[str, Any], completion: Dict[str, Any]) -> None:
    state_dict = state.__dict__ if hasattr(state, "__dict__") else dict(state)
    pdf_path = params.get("pdf_path") or state_dict.get("pdf_path")
    prompt = params.get("prompt")
    mode = params.get("mode")
    selected_agents = params.get("selected_agents") or state_dict.get("selected_agents") or []
    started_at = state_dict.get("started_at")
    finished_at = state_dict.get("finished_at")
    duration_seconds = completion.get("duration_seconds")
    findings_count = int(completion.get("findings_count") or len(state_dict.get("findings", [])))
    artifacts_count = int(completion.get("artifacts_count") or len(state_dict.get("artifacts", {})))

    run_state = {
      "validated_findings": state_dict.get("validated_findings") or state_dict.get("findings", []),
      "audit_retrieval": state_dict.get("audit_retrieval", []),
      "pdf_text": state_dict.get("pdf_text"),
    }
    rfi = state_dict.get("rfi_metrics")
    if not isinstance(rfi, dict) or not rfi:
      rfi = compute_rfi_from_state(run_state)

    persisted = PersistedRun(
      task_id=task_id,
      status=completion.get("status", state_dict.get("status", "unknown")),
      pdf_path=pdf_path,
      prompt=prompt,
      mode=mode,
      selected_agents=list(selected_agents) if isinstance(selected_agents, list) else [],
      started_at=started_at,
      finished_at=finished_at,
      duration_seconds=duration_seconds,
      findings_count=findings_count,
      artifacts_count=artifacts_count,
      kpis=kpis,
      rfi=rfi,
      metadata={
        "params": params,
        "return_code": state_dict.get("return_code"),
        "warnings": self.get_warnings(task_id),
      },
    )

    self._upsert(persisted)
    self.add_artifacts(task_id, state_dict.get("artifacts", {}))
    self._trim_if_needed()

  def record_warning(self, task_id: str, payload: Dict[str, Any]) -> None:
    with self._conn() as conn:
      conn.execute(
        "INSERT INTO warnings(task_id, title, message, category, created_at) VALUES (?, ?, ?, ?, ?)",
        (
          task_id,
          payload.get("title"),
          payload.get("message"),
          payload.get("category"),
          payload.get("ts") or datetime.now().isoformat(),
        ),
      )

  def get_warnings(self, task_id: str) -> List[Dict[str, Any]]:
    with self._conn() as conn:
      cur = conn.execute(
        "SELECT title, message, category, created_at FROM warnings WHERE task_id = ? ORDER BY created_at",
        (task_id,),
      )
      rows = cur.fetchall()
    return [
      {
        "title": row[0],
        "message": row[1],
        "category": row[2],
        "created_at": row[3],
      }
      for row in rows
    ]

  def _upsert(self, run: PersistedRun) -> None:
    data = asdict(run)
    with self._conn() as conn:
      conn.execute(
        """
        INSERT INTO analyses (
          task_id, status, pdf_path, prompt, mode, selected_agents,
          started_at, finished_at, duration_seconds,
          findings_count, artifacts_count,
          kpis_json, rfi_json, metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(task_id) DO UPDATE SET
          status=excluded.status,
          pdf_path=excluded.pdf_path,
          prompt=excluded.prompt,
          mode=excluded.mode,
          selected_agents=excluded.selected_agents,
          started_at=excluded.started_at,
          finished_at=excluded.finished_at,
          duration_seconds=excluded.duration_seconds,
          findings_count=excluded.findings_count,
          artifacts_count=excluded.artifacts_count,
          kpis_json=excluded.kpis_json,
          rfi_json=excluded.rfi_json,
          metadata_json=excluded.metadata_json
        """,
        (
          data["task_id"],
          data["status"],
          data["pdf_path"],
          data["prompt"],
          data["mode"],
          json.dumps(data["selected_agents"], ensure_ascii=False),
          data["started_at"],
          data["finished_at"],
          data["duration_seconds"],
          data["findings_count"],
          data["artifacts_count"],
          json.dumps(data["kpis"], ensure_ascii=False),
          json.dumps(data["rfi"], ensure_ascii=False),
          json.dumps(data["metadata"], ensure_ascii=False),
        ),
      )

  def add_artifacts(self, task_id: str, artifacts: Dict[str, str]) -> None:
    if not artifacts:
      return
    rows = [(task_id, art_id, path) for art_id, path in artifacts.items()]
    with self._conn() as conn:
      conn.executemany("INSERT OR REPLACE INTO artifacts(task_id, artifact_id, path) VALUES (?, ?, ?)", rows)

  def list(self, limit: int = 100, status: Optional[str] = None) -> List[Dict[str, Any]]:
    query = "SELECT task_id, status, pdf_path, prompt, mode, selected_agents, started_at, finished_at, duration_seconds, findings_count, artifacts_count, kpis_json, rfi_json, metadata_json FROM analyses"
    params: List[Any] = []
    if status:
      query += " WHERE status = ?"
      params.append(status)
    query += " ORDER BY datetime(finished_at) DESC LIMIT ?"
    params.append(limit)

    with self._conn() as conn:
      cur = conn.execute(query, params)
      rows = cur.fetchall()
    return [self._from_row(row) for row in rows]

  def get(self, task_id: str) -> Optional[Dict[str, Any]]:
    with self._conn() as conn:
      cur = conn.execute(
        "SELECT task_id, status, pdf_path, prompt, mode, selected_agents, started_at, finished_at, duration_seconds, findings_count, artifacts_count, kpis_json, rfi_json, metadata_json FROM analyses WHERE task_id = ?",
        (task_id,),
      )
      row = cur.fetchone()
      if not row:
        return None
    record = self._from_row(row)
    record["warnings"] = self.get_warnings(task_id)
    return record

  def get_artifacts(self, task_id: str) -> List[Dict[str, str]]:
    with self._conn() as conn:
      cur = conn.execute("SELECT artifact_id, path FROM artifacts WHERE task_id = ?", (task_id,))
      rows = cur.fetchall()
    return [{"artifact_id": aid, "path": path} for aid, path in rows]

  def _from_row(self, row: Iterable[Any]) -> Dict[str, Any]:
    (
      task_id,
      status,
      pdf_path,
      prompt,
      mode,
      selected_agents,
      started_at,
      finished_at,
      duration_seconds,
      findings_count,
      artifacts_count,
      kpis_json,
      rfi_json,
      metadata_json,
    ) = row

    return {
      "task_id": task_id,
      "status": status,
      "pdf_path": pdf_path,
      "prompt": prompt,
      "mode": mode,
      "selected_agents": json.loads(selected_agents or "[]"),
      "started_at": started_at,
      "finished_at": finished_at,
      "duration_seconds": duration_seconds,
      "findings_count": findings_count,
      "artifacts_count": artifacts_count,
      "kpis": json.loads(kpis_json or "{}"),
      "rfi": json.loads(rfi_json or "{}"),
      "metadata": json.loads(metadata_json or "{}"),
      "artifacts": self.get_artifacts(task_id),
    }

  def _trim_if_needed(self) -> None:
    if not _MAX_ROWS:
      return

    with self._conn() as conn:
      cur = conn.execute("SELECT COUNT(*) FROM analyses")
      (count,) = cur.fetchone() or (0,)
      if count <= _MAX_ROWS:
        return

      offset = _MAX_ROWS // 10 or 1
      conn.execute(
        "DELETE FROM analyses WHERE task_id IN (SELECT task_id FROM analyses ORDER BY datetime(finished_at) ASC LIMIT ?)",
        (offset,),
      )
      conn.execute(
        "DELETE FROM artifacts WHERE task_id NOT IN (SELECT task_id FROM analyses)",
      )
      conn.execute(
        "DELETE FROM warnings WHERE task_id NOT IN (SELECT task_id FROM analyses)",
      )

