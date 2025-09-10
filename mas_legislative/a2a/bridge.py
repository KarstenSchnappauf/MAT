import asyncio
import json
import os
import shlex
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class TaskState:
    task_id: str
    status: str = "queued"  # queued|running|succeeded|failed
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    params: Dict[str, Any] = field(default_factory=dict)
    messages: List[Dict[str, Any]] = field(default_factory=list)
    artifacts: Dict[str, str] = field(default_factory=dict)  # artifact_id -> path
    return_code: Optional[int] = None


_TASKS: Dict[str, TaskState] = {}
_EVENT_QUEUES: Dict[str, asyncio.Queue] = {}


def _make_task_id() -> str:
    return "tsk_" + uuid.uuid4().hex[:12]


def get_event_queue(task_id: str) -> Optional[asyncio.Queue]:
    return _EVENT_QUEUES.get(task_id)


async def start_task(params: Dict[str, Any]) -> Dict[str, Any]:
    """Start a MAS run using the existing CLI contract in a subprocess.

    params may contain: pdf_path, prompt, output, flags{ pdf(bool), audit(str), eval(bool), eval_pdf, eval_csv }
    """
    task_id = _make_task_id()
    state = TaskState(task_id=task_id, params=params)
    _TASKS[task_id] = state
    q: asyncio.Queue = asyncio.Queue()
    _EVENT_QUEUES[task_id] = q

    async def _runner():
        state.status = "running"
        state.started_at = datetime.now().isoformat()
        await q.put({"type": "status", "status": state.status, "ts": state.started_at})

        cmd = _build_cli_command(params)
        await q.put({"type": "command", "cmd": cmd, "ts": datetime.now().isoformat()})
        env = os.environ.copy()
        env.setdefault("PYTHONUNBUFFERED", "1")
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )

        assert proc.stdout is not None
        async for line in proc.stdout:
            text = line.decode(errors="ignore").rstrip("\n")
            msg = {"type": "log", "text": text, "ts": datetime.now().isoformat()}
            state.messages.append(msg)
            # artifact hints
            _detect_artifacts_from_line(state, text)
            await q.put(msg)

        rc = await proc.wait()
        state.return_code = rc
        state.finished_at = datetime.now().isoformat()
        state.status = "succeeded" if rc == 0 else "failed"
        await q.put({"type": "status", "status": state.status, "rc": rc, "ts": state.finished_at})
        await q.put("__A2A_EOF__")

    asyncio.create_task(_runner())
    return {"task_id": task_id, "status": state.status, "created_at": state.created_at}


def _build_cli_command(params: Dict[str, Any]) -> str:
    """Build a CLI command that runs under the intended conda env (default: 'mat').

    Priority:
    1) MAT_PYTHON absolute path
    2) conda run -n MAT_CONDA_ENV python
    3) fallback: python3 (best-effort)
    """
    env_python = os.getenv("MAT_PYTHON", "").strip()
    conda_env = os.getenv("MAT_CONDA_ENV", "mat").strip()
    if env_python and os.path.exists(env_python):
        py = shlex.quote(env_python)
    else:
        # Prefer conda-run invocation to ensure correct environment linking
        py = f"conda run -n {shlex.quote(conda_env)} python"
    module = "-u -m mas_legislative.main"

    # Assemble command as a string (since 'py' may be a compound command)
    cmd_parts: List[str] = [py, module]
    pdf_path = params.get("pdf_path")
    prompt = params.get("prompt")
    output = params.get("output")
    flags = params.get("flags", {}) or {}
    if pdf_path:
        cmd_parts.append(shlex.quote(str(pdf_path)))
    if prompt:
        cmd_parts.extend(["--prompt", shlex.quote(str(prompt))])
    if output:
        cmd_parts.extend(["-o", shlex.quote(str(output))])
    if isinstance(flags.get("pdf"), bool) and flags.get("pdf"):
        cmd_parts.append("--pdf")
    audit = flags.get("audit")
    if isinstance(audit, str) and audit in {"none", "light", "full"}:
        cmd_parts.extend(["--audit", audit])
    if flags.get("eval"):
        cmd_parts.append("--eval")
        if flags.get("eval_pdf"):
            cmd_parts.extend(["--eval-pdf", shlex.quote(str(flags.get("eval_pdf")))])
        if flags.get("eval_csv"):
            cmd_parts.extend(["--eval-csv", shlex.quote(str(flags.get("eval_csv")))])
    return " ".join(cmd_parts)


def _detect_artifacts_from_line(state: TaskState, line: str) -> None:
    # Heuristics: capture report path, pdf path, audit jsonl, csv appended
    line_l = line.lower()
    def _add(art_id: str, path: str):
        if path and os.path.exists(path):
            state.artifacts[art_id] = os.path.abspath(path)

    # Simple patterns
    if "report" in line_l and (".md" in line_l or ".pdf" in line_l):
        for token in line.split():
            if token.endswith(".md"):
                _add("report_md", token)
            if token.endswith(".pdf"):
                _add("report_pdf", token)
    if "audit" in line_l and line_l.endswith(".jsonl"):
        for token in line.split():
            if token.endswith(".jsonl"):
                _add("audit_jsonl", token)
    if ".csv" in line_l and ("eval" in line_l or "lcgs" in line_l):
        for token in line.split():
            if token.endswith(".csv"):
                _add("eval_csv", token)


async def get_task_state(task_id: str) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    return {
        "task_id": st.task_id,
        "status": st.status,
        "created_at": st.created_at,
        "started_at": st.started_at,
        "finished_at": st.finished_at,
        "params": st.params,
        "artifacts": list(st.artifacts.keys()),
        "return_code": st.return_code,
    }


async def list_messages(task_id: str, since: Optional[str] = None) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    msgs = st.messages
    if since:
        msgs = [m for m in msgs if m.get("ts", "") > since]
    return {"task_id": task_id, "messages": msgs}


async def list_artifacts(task_id: str) -> Dict[str, Any]:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    items = []
    for aid, path in st.artifacts.items():
        items.append({"artifact_id": aid, "path": path, "exists": os.path.exists(path)})
    return {"task_id": task_id, "artifacts": items}


async def get_artifact_path(task_id: str, artifact_id: str) -> str:
    st = _TASKS.get(task_id)
    if not st:
        raise ValueError("unknown task")
    path = st.artifacts.get(artifact_id)
    if not path:
        raise ValueError("artifact not found")
    return path


